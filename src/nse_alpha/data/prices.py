"""Historical price adapters with chunked downloads and an incremental CSV cache."""
from __future__ import annotations
from pathlib import Path
import logging
import pandas as pd

LOG = logging.getLogger(__name__)
PRICE_COLUMNS = ["date", "symbol", "open", "high", "low", "close", "volume"]


def load_price_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"])
    required = {"date", "symbol", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Price CSV missing required columns: {sorted(missing)}")
    df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()
    for col in ("open", "high", "low", "close", "volume"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["date", "symbol", "close"]).sort_values(["symbol", "date"])


def _normalise_download(raw: pd.DataFrame, ticker_to_symbol: dict[str, str]) -> list[pd.DataFrame]:
    if raw.empty:
        return []
    frames = []
    if isinstance(raw.columns, pd.MultiIndex):
        level0 = set(map(str, raw.columns.get_level_values(0)))
        level1 = set(map(str, raw.columns.get_level_values(1)))
        ticker_level = 0 if level0.intersection(ticker_to_symbol) else 1
        for ticker in ticker_to_symbol:
            try:
                one = raw.xs(ticker, axis=1, level=ticker_level, drop_level=True).copy()
            except KeyError:
                continue
            one = one.reset_index()
            one.columns = [str(c) for c in one.columns]
            date_col = next((c for c in one if c.lower() in {"date", "datetime"}), None)
            if not date_col or "Close" not in one:
                continue
            one = one.rename(columns={date_col: "date", "Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
            one["symbol"] = ticker_to_symbol[ticker]
            frames.append(one[[c for c in PRICE_COLUMNS if c in one]])
    else:
        one = raw.reset_index()
        one.columns = [str(c) for c in one.columns]
        date_col = next((c for c in one if c.lower() in {"date", "datetime"}), None)
        if date_col and "Close" in one and len(ticker_to_symbol) == 1:
            one = one.rename(columns={date_col: "date", "Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
            one["symbol"] = next(iter(ticker_to_symbol.values()))
            frames.append(one[[c for c in PRICE_COLUMNS if c in one]])
    return frames



def _history_recovery_symbols(cached: pd.DataFrame, minimum_observations: int = 1260) -> set[str]:
    """Identify cached symbols with fewer than five years of daily observations."""
    if cached.empty or not {"symbol", "date"}.issubset(cached.columns):
        return set()
    counts = cached.groupby("symbol")["date"].count()
    return set(counts[counts < minimum_observations].index.astype(str))


def _recent_recovery_attempts(path: Path, cooldown_days: int = 30) -> set[str]:
    if not path.exists():
        return set()
    try:
        attempts = pd.read_csv(path, parse_dates=["attempted_at"])
        cutoff = pd.Timestamp.now(tz="UTC").tz_localize(None) - pd.Timedelta(days=cooldown_days)
        attempts["attempted_at"] = pd.to_datetime(attempts["attempted_at"], errors="coerce", utc=True).dt.tz_localize(None)
        return set(attempts.loc[attempts["attempted_at"] >= cutoff, "symbol"].astype(str))
    except Exception:
        return set()

def fetch_yfinance(symbols: list[str], period: str = "10y", interval: str = "1d",
                   cache_path: str | Path = "data/cache/prices_daily.csv",
                   chunk_size: int = 40, refresh: bool = False) -> pd.DataFrame:
    """Download in chunks and maintain a local cache with full history for new tickers."""
    import yfinance as yf
    symbols = sorted(set(str(s).upper().strip() for s in symbols if str(s).strip()))
    cache_file = Path(cache_path)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cached = pd.DataFrame(columns=PRICE_COLUMNS)
    if cache_file.exists() and not refresh:
        try:
            cached = load_price_csv(cache_file)
        except Exception as exc:
            LOG.warning("Ignoring unreadable price cache %s: %s", cache_file, exc)
    if refresh:
        cached = pd.DataFrame(columns=PRICE_COLUMNS)
    cached_symbols = set(cached.get("symbol", pd.Series(dtype=str)).astype(str))
    missing = [s for s in symbols if s not in cached_symbols]
    recovery_candidates = _history_recovery_symbols(cached)
    recovery_log = cache_file.with_name("price_history_recovery_attempts.csv")
    recently_attempted = _recent_recovery_attempts(recovery_log, cooldown_days=30)
    recovery = recovery_candidates - recently_attempted
    full_history = sorted(set(missing).union(recovery))
    existing = [s for s in symbols if s in cached_symbols and s not in recovery]
    # Refresh each symbol from its own last date. The previous implementation used
    # one global maximum date, which could leave stale symbols permanently stale.
    per_symbol_last = (cached.groupby("symbol")["date"].max().to_dict() if not cached.empty else {})
    LOG.info("Price cache hit: %d | new tickers: %d | old listings with incomplete cached history to redownload: %d | incremental refresh: %d",
             len(existing), len(missing), len(recovery), len(existing))

    def download_batches(batch_symbols: list[str], start_date: str | None) -> list[pd.DataFrame]:
        results: list[pd.DataFrame] = []
        for offset in range(0, len(batch_symbols), max(1, chunk_size)):
            batch = batch_symbols[offset:offset + chunk_size]
            ticker_map = {f"{sym}.NS": sym for sym in batch}
            try:
                kwargs = {"tickers": list(ticker_map), "interval": interval, "auto_adjust": True,
                          "group_by": "ticker", "progress": False, "threads": True}
                if start_date is None:
                    kwargs["period"] = period
                else:
                    kwargs["start"] = start_date
                raw = yf.download(**kwargs)
                results.extend(_normalise_download(raw, ticker_map))
                LOG.info("Downloaded price batch %d-%d of %d", offset + 1,
                         min(offset + len(batch), len(batch_symbols)), len(batch_symbols))
            except Exception as exc:
                LOG.warning("Price batch failed (%s): %s", ",".join(batch[:5]), exc)
        return results

    downloaded = []
    if full_history:
        downloaded.extend(download_batches(full_history, None))
    if recovery:
        old_attempts = pd.read_csv(recovery_log) if recovery_log.exists() else pd.DataFrame(columns=["symbol", "attempted_at"])
        new_attempts = pd.DataFrame({"symbol": sorted(recovery), "attempted_at": pd.Timestamp.now(tz="UTC").isoformat()})
        pd.concat([old_attempts, new_attempts], ignore_index=True).drop_duplicates("symbol", keep="last").to_csv(recovery_log, index=False)
    # Individual requests avoid a single stale/active symbol controlling the refresh
    # window for every other ticker. Batch symbols sharing the same start date.
    refresh_groups: dict[str, list[str]] = {}
    if not refresh:
        for symbol in existing:
            last = pd.Timestamp(per_symbol_last[symbol])
            start_date = (last - pd.Timedelta(days=14)).date().isoformat()
            refresh_groups.setdefault(start_date, []).append(symbol)
    for start_date, batch_symbols in refresh_groups.items():
        downloaded.extend(download_batches(batch_symbols, start_date))
    fresh = pd.concat(downloaded, ignore_index=True) if downloaded else pd.DataFrame(columns=PRICE_COLUMNS)
    combined = pd.concat([cached, fresh], ignore_index=True) if not cached.empty or not fresh.empty else pd.DataFrame(columns=PRICE_COLUMNS)
    if combined.empty:
        raise RuntimeError("No price data returned. Check Yahoo Finance connectivity or use --prices-csv.")
    combined["date"] = pd.to_datetime(combined["date"], errors="coerce")
    combined["symbol"] = combined["symbol"].astype(str).str.upper()
    combined = combined.dropna(subset=["date", "close"]).drop_duplicates(["symbol", "date"], keep="last")
    combined["close"] = pd.to_numeric(combined["close"], errors="coerce")
    combined = combined[combined["close"] > 0]
    combined = combined[combined["symbol"].isin(symbols)].sort_values(["symbol", "date"])
    combined.to_csv(cache_file, index=False)
    return combined.reset_index(drop=True)
