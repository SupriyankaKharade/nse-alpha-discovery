"""Load, classify and filter the NSE company universe."""
from pathlib import Path
import pandas as pd

REQUIRED = {"symbol", "company_name", "sector", "market_cap_cr", "promoter_holding_pct"}


def classify_market_cap(df: pd.DataFrame) -> pd.DataFrame:
    """Assign AMFI-style size buckets using an official rank if supplied.

    If market_cap_rank is absent, derive ranks from the complete CSV supplied by
    the user. That fallback is only valid when the CSV contains the full market
    universe; a pre-filtered CSV will produce misleading size classifications.
    """
    result = df.copy()
    if "market_cap_rank" in result.columns:
        ranks = pd.to_numeric(result["market_cap_rank"], errors="coerce")
        rank_source = "official_input"
    else:
        ranks = result["market_cap_cr"].rank(method="first", ascending=False)
        rank_source = "derived_from_supplied_csv"
    result["market_cap_rank"] = ranks.astype("Int64")
    result["market_cap_rank_source"] = rank_source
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
    for col in ("market_cap_cr", "promoter_holding_pct"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["symbol", "market_cap_cr", "promoter_holding_pct"])
    df = df.drop_duplicates(subset=["symbol"], keep="last").reset_index(drop=True)
    return classify_market_cap(df)


def filter_universe(df: pd.DataFrame, min_market_cap_cr: float = 5000,
                    min_promoter_holding_pct: float = 40) -> pd.DataFrame:
    mask = ((df["market_cap_cr"] > min_market_cap_cr) &
            (df["promoter_holding_pct"] > min_promoter_holding_pct))
    return df.loc[mask].copy().reset_index(drop=True)
