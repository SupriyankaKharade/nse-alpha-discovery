"""Refresh a broad NSE equity universe and enrich it with cached Yahoo metadata.

NSE provides the security master; Yahoo Finance is an unofficial metadata/price
adapter. Yahoo insider ownership is deliberately NOT mislabeled as promoter holding.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import logging
import re
import time
import pandas as pd
import requests

LOG = logging.getLogger(__name__)
NSE_HOME = "https://www.nseindia.com/"
NSE_EQUITY_CSV = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_SME_CSV = "https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/125 Safari/537.36",
    "Accept": "text/csv,application/csv,application/octet-stream,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": NSE_HOME,
}


def _fetch_nse_master(include_sme: bool = True) -> pd.DataFrame:
    session = requests.Session()
    session.headers.update(HEADERS)
    session.get(NSE_HOME, timeout=20)
    response = session.get(NSE_EQUITY_CSV, timeout=45)
    response.raise_for_status()
    from io import BytesIO
    master = pd.read_csv(BytesIO(response.content))
    master.columns = [re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_") for c in master.columns]
    symbol_col = next((c for c in master if c in {"symbol", "ticker"}), None)
    name_col = next((c for c in master if "company" in c or c in {"name_of_company", "name"}), None)
    series_col = next((c for c in master if c == "series"), None)
    isin_col = next((c for c in master if "isin" in c), None)
    if not symbol_col or not name_col:
        raise ValueError(f"Unexpected NSE equity master columns: {list(master.columns)}")
    keep = [symbol_col, name_col] + ([isin_col] if isin_col else [])
    all_main = master[keep + ([series_col] if series_col else [])].copy()
    if series_col:
        main_excluded = all_main[~all_main[series_col].astype(str).str.upper().str.strip().eq("EQ")].copy()
        main_excluded["master_exclusion_reason"] = "non_EQ_series"
        master = all_main[all_main[series_col].astype(str).str.upper().str.strip().eq("EQ")].copy()
        main_excluded = main_excluded.drop(columns=[series_col], errors="ignore")
    else:
        main_excluded = pd.DataFrame(columns=keep + ["master_exclusion_reason"])
    master = master[keep].copy().rename(columns={symbol_col: "symbol", name_col: "company_name"})
    main_excluded = main_excluded.rename(columns={symbol_col: "symbol", name_col: "company_name"})
    master["listing_board"] = "NSE_MAINBOARD"
    if include_sme:
        try:
            sme_response = session.get(NSE_SME_CSV, timeout=30)
            sme_response.raise_for_status()
            sme = pd.read_csv(BytesIO(sme_response.content))
            sme.columns = [re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_") for c in sme.columns]
            sme_symbol = next((c for c in sme if c in {"symbol", "ticker"}), None)
            sme_name = next((c for c in sme if "company" in c or c in {"name_of_company", "name"}), None)
            if sme_symbol and sme_name:
                sme = sme[[sme_symbol, sme_name]].rename(columns={sme_symbol: "symbol", sme_name: "company_name"})
                sme["listing_board"] = "NSE_SME"
                master = pd.concat([master, sme], ignore_index=True)
            else:
                LOG.warning("SME list returned unexpected columns; mainboard list retained")
        except Exception as exc:
            LOG.warning("Could not refresh NSE SME list; continuing with mainboard EQ list: %s", exc)
    master["symbol"] = master["symbol"].astype(str).str.upper().str.strip()
    master["company_name"] = master["company_name"].astype(str).str.strip()
    # Equity-segment master can include non-common-equity instruments; preserve an audit.
    non_common = r"\b(ETF|EXCHANGE TRADED FUND|REIT|INVIT|SGB|SOVEREIGN GOLD|MUTUAL FUND|PREFERENCE SHARE|WARRANT|DEBENTURE|BOND)\b"
    mask_non_common = master["company_name"].str.upper().str.contains(non_common, regex=True, na=False)
    name_excluded = master.loc[mask_non_common].copy()
    name_excluded["master_exclusion_reason"] = "non_common_equity_name_rule"
    master = master.loc[~mask_non_common].copy()
    master["yahoo_ticker"] = master["symbol"] + ".NS"
    master = master[master["symbol"].str.fullmatch(r"[A-Z0-9&._-]+", na=False)]
    exclusions = pd.concat([main_excluded, name_excluded], ignore_index=True, sort=False)
    return master.drop_duplicates("symbol", keep="first").reset_index(drop=True), exclusions


def _metadata_one(symbol: str) -> dict:
    import yfinance as yf
    last_error = None
    for attempt in range(3):
        try:
            ticker = yf.Ticker(f"{symbol}.NS")
            info = ticker.get_info() or {}
            market_cap = info.get("marketCap")
            sector = info.get("sector") or info.get("industry") or "Unknown"
            source = "yahoo_info"
            # Recovery path: estimate current equity value from fast_info price x shares.
            # This is a fallback estimate, not an official exchange market cap.
            if not market_cap:
                try:
                    fast = ticker.fast_info
                    price = fast.get("last_price") or fast.get("regular_market_price")
                    shares = fast.get("shares") or info.get("sharesOutstanding")
                    if price and shares:
                        market_cap = float(price) * float(shares)
                        source = "yahoo_price_times_shares_estimate"
                except Exception:
                    pass
            return {
                "symbol": symbol,
                "sector": sector,
                "market_cap_cr": (float(market_cap) / 1e7) if market_cap else float("nan"),
                "metadata_status": "ok" if market_cap else "missing_market_cap_after_fallback",
                "market_cap_data_source": source if market_cap else "unavailable",
                "metadata_fetched_at": pd.Timestamp.utcnow().isoformat(),
            }
        except Exception as exc:
            last_error = str(exc)
            time.sleep(1.0 * (attempt + 1))
    return {"symbol": symbol, "sector": "Unknown", "market_cap_cr": float("nan"),
            "metadata_status": f"failed:{last_error}", "metadata_fetched_at": pd.Timestamp.utcnow().isoformat()}


def build_nse_universe(output_csv: str | Path = "data/raw/universe.csv",
                       cache_csv: str | Path = "data/cache/yahoo_metadata.csv",
                       workers: int = 4, refresh_metadata: bool = False) -> pd.DataFrame:
    """Download the NSE EQ master, incrementally enrich metadata, and save full universe."""
    LOG.info("Downloading official NSE equity security master")
    master, master_exclusions = _fetch_nse_master(include_sme=True)
    LOG.info("NSE common-equity universe contains %d symbols; master-level exclusions: %d", len(master), len(master_exclusions))
    master_exclusions_path = Path(output_csv).parent / "nse_master_exclusions.csv"
    master_exclusions_path.parent.mkdir(parents=True, exist_ok=True)
    master_exclusions.to_csv(master_exclusions_path, index=False)
    cache_path = Path(cache_csv)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.exists() and not refresh_metadata:
        cache = pd.read_csv(cache_path)
    else:
        cache = pd.DataFrame(columns=["symbol", "sector", "market_cap_cr", "metadata_status", "metadata_fetched_at"])
    cache = cache.drop_duplicates("symbol", keep="last")
    # Retry prior missing/failed market-cap records on each universe refresh.
    if "metadata_status" in cache:
        retry_symbols = set(cache.loc[~cache["metadata_status"].astype(str).eq("ok"), "symbol"].astype(str))
    else:
        retry_symbols = set()
    known = set(cache["symbol"].astype(str)) - retry_symbols
    missing = [s for s in master["symbol"].tolist() if s not in known]
    LOG.info("Metadata cache hit: %d | to fetch: %d", len(master) - len(missing), len(missing))
    fetched = []
    if missing:
        with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
            futures = {pool.submit(_metadata_one, symbol): symbol for symbol in missing}
            for i, future in enumerate(as_completed(futures), 1):
                fetched.append(future.result())
                if i % 100 == 0:
                    LOG.info("Metadata enriched %d/%d new symbols", i, len(missing))
    if fetched:
        cache = pd.concat([cache, pd.DataFrame(fetched)], ignore_index=True)
        cache = cache.drop_duplicates("symbol", keep="last")
    cache.to_csv(cache_path, index=False)
    universe = master.merge(cache, on="symbol", how="left", validate="one_to_one")
    universe["promoter_holding_pct"] = float("nan")  # Never substitute insider ownership for promoter data.
    universe["promoter_data_status"] = "not_available_from_yahoo_metadata"
    universe["source"] = "NSE_EQ_master+Yahoo_Finance_metadata"
    universe["universe_as_of"] = pd.Timestamp.utcnow().date().isoformat()
    out = Path(output_csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    universe.to_csv(out, index=False)
    LOG.info("Saved %d NSE EQ securities to %s", len(universe), out)
    return universe
