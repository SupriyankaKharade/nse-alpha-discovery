"""Transparent rule-based research flags; not investment recommendations."""
from __future__ import annotations
import pandas as pd
from nse_alpha.algorithms.heaps import top_k


def score_opportunities(metrics: pd.DataFrame, k: int = 20) -> pd.DataFrame:
    if metrics.empty:
        return metrics.copy()
    df = metrics.copy()
    # A simple, explainable score. Missing inputs contribute zero; no ML claims.
    for col in ("return_60d", "return_252d", "volume_ratio", "positive_day_ratio"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["momentum_score"] = df["return_60d"].fillna(0) * 0.35 + df["return_252d"].fillna(0) * 0.35
    df["volume_score"] = ((df["volume_ratio"].fillna(1).clip(0, 5) - 1) / 4) * 0.15
    df["consistency_score"] = (df["positive_day_ratio"].fillna(0.5) - 0.5) * 0.30
    df["risk_penalty"] = df["annualized_volatility"].fillna(0.5).clip(0, 1) * 0.10
    df["opportunity_score"] = df["momentum_score"] + df["volume_score"] + df["consistency_score"] - df["risk_penalty"]
    df["research_flags"] = df.apply(_flags, axis=1)
    selected = top_k(((str(row.symbol), float(row.opportunity_score)) for row in df.itertuples()), k)
    rank = {symbol: idx + 1 for idx, (symbol, _) in enumerate(selected)}
    df["rank"] = df["symbol"].map(rank)
    return df.sort_values(["rank", "opportunity_score"], ascending=[True, False], na_position="last")


def _flags(row: pd.Series) -> str:
    flags = []
    if bool(row.get("breakout_50d", False)):
        flags.append("close_above_prior_50d_high")
    if pd.notna(row.get("volume_ratio")) and row["volume_ratio"] >= 1.5:
        flags.append("volume_above_1_5x_average")
    if pd.notna(row.get("return_60d")) and row["return_60d"] > 0:
        flags.append("positive_60d_momentum")
    if pd.notna(row.get("return_252d")) and row["return_252d"] > 0:
        flags.append("positive_252d_momentum")
    return ";".join(flags) if flags else "no_positive_rule_flags"
