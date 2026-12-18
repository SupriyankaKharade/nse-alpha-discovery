"""Load and validate the user-maintained NSE universe."""
from pathlib import Path
import pandas as pd

REQUIRED = {"symbol", "company_name", "sector", "market_cap_cr", "promoter_holding_pct"}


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
    return df.drop_duplicates(subset=["symbol"], keep="last").reset_index(drop=True)


def filter_universe(df: pd.DataFrame, min_market_cap_cr: float = 5000,
                    min_promoter_holding_pct: float = 40) -> pd.DataFrame:
    mask = ((df["market_cap_cr"] > min_market_cap_cr) &
            (df["promoter_holding_pct"] > min_promoter_holding_pct))
    return df.loc[mask].copy().reset_index(drop=True)
