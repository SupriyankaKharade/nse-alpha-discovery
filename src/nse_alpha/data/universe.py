"""Full-universe loading, classification and auditable eligibility screening."""
from __future__ import annotations
from pathlib import Path
import pandas as pd

REQUIRED = {"symbol", "company_name", "sector", "market_cap_cr"}


def classify_market_cap(df: pd.DataFrame) -> pd.DataFrame:
    """Classify the COMPLETE input universe; official AMFI rank wins when supplied.

    If no official rank is supplied, ranks are estimates based on current market cap
    across the entire downloaded NSE equity master after metadata enrichment.
    They are not represented as official AMFI classifications.
    """
    result = df.copy()
    if "market_cap_rank" in result.columns and pd.to_numeric(result["market_cap_rank"], errors="coerce").notna().any():
        ranks = pd.to_numeric(result["market_cap_rank"], errors="coerce")
        source = result.get("market_cap_rank_source", pd.Series("official_amfi_input", index=result.index)).fillna("official_amfi_input")
    else:
        ranks = pd.to_numeric(result["market_cap_cr"], errors="coerce").rank(method="first", ascending=False)
        source = pd.Series("estimated_full_nse_market_cap", index=result.index)
    result["market_cap_rank"] = ranks.astype("Int64")
    result["market_cap_rank_source"] = source
    result["market_cap_segment"] = "unclassified"
    result.loc[ranks.between(1, 100), "market_cap_segment"] = "large_cap"
    result.loc[ranks.between(101, 250), "market_cap_segment"] = "mid_cap"
    result.loc[ranks.ge(251), "market_cap_segment"] = "small_cap"
    return result


def load_universe(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"Universe CSV missing required columns: {sorted(missing)}")
    df = df.copy()
    df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()
    for col in ("market_cap_cr", "promoter_holding_pct", "market_cap_rank"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df["promoter_holding_pct"] = pd.to_numeric(df.get("promoter_holding_pct"), errors="coerce")
    df["sector"] = df["sector"].fillna("Unknown").replace("", "Unknown")
    df = df.dropna(subset=["symbol"]).drop_duplicates(subset=["symbol"], keep="last").reset_index(drop=True)
    # Classification MUST happen before any market-cap/promoter/price filter.
    return classify_market_cap(df)


def screen_universe(
    df: pd.DataFrame,
    min_market_cap_cr: float = 0,
    min_promoter_holding_pct: float = 0,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return eligible rows and an exclusion ledger with explicit reasons.

    Missing promoter data is permitted only when no promoter threshold is requested.
    A non-zero threshold treats missing promoter data as ineligible, never as zero.
    """
    work = df.copy()
    reasons: list[list[str]] = [[] for _ in range(len(work))]
    for pos, (_, row) in enumerate(work.iterrows()):
        cap = pd.to_numeric(pd.Series([row.get("market_cap_cr")]), errors="coerce").iloc[0]
        promoter = pd.to_numeric(pd.Series([row.get("promoter_holding_pct")]), errors="coerce").iloc[0]
        if pd.isna(cap) or cap <= 0:
            reasons[pos].append("missing_or_invalid_market_cap")
        elif cap < min_market_cap_cr:
            reasons[pos].append("market_cap_below_threshold")
        if min_promoter_holding_pct > 0:
            if pd.isna(promoter):
                reasons[pos].append("missing_promoter_holding_data")
            elif promoter < min_promoter_holding_pct:
                reasons[pos].append("promoter_holding_below_threshold")
    work["fundamental_screen_status"] = ["PASS" if not r else "EXCLUDED" for r in reasons]
    work["fundamental_exclusion_reason"] = [";".join(r) for r in reasons]
    excluded = work.loc[work["fundamental_screen_status"].eq("EXCLUDED")].copy()
    eligible = work.loc[work["fundamental_screen_status"].eq("PASS")].copy()
    return eligible.reset_index(drop=True), excluded.reset_index(drop=True)


def filter_universe(df: pd.DataFrame, min_market_cap_cr: float = 0,
                    min_promoter_holding_pct: float = 0) -> pd.DataFrame:
    """Backward-compatible wrapper; use screen_universe for an audit ledger."""
    eligible, _ = screen_universe(df, min_market_cap_cr, min_promoter_holding_pct)
    return eligible
