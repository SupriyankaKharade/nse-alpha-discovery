"""Sector/size-relative cross-sectional research score; deliberately not a forecast."""
from __future__ import annotations
import numpy as np
import pandas as pd

WEIGHTS = {
    "return_21d": 0.05, "return_63d": 0.10, "return_126d": 0.10,
    "return_252d": 0.15, "return_756d": 0.15, "volume_ratio": 0.08,
    "positive_day_ratio": 0.08, "annualized_volatility": 0.12,
    "max_drawdown_observed": 0.10, "uptrend_lis_20d": 0.04,
    "return_skew_1y": 0.03,
}
LOWER_IS_BETTER = {"annualized_volatility"}  # drawdown closer to zero is better
MIN_SECTOR_SIZE_PEERS = 10
MIN_SIZE_PEERS = 20
MIN_MARKET_PEERS = 30


def _rank_pct(series: pd.Series, higher: bool) -> pd.Series:
    return series.rank(method="average", pct=True, ascending=higher) * 100.0


def _relative_percentile(df: pd.DataFrame, column: str) -> tuple[pd.Series, pd.Series]:
    higher = column not in LOWER_IS_BETTER
    values = pd.to_numeric(df[column], errors="coerce")
    result = pd.Series(np.nan, index=df.index, dtype=float)
    method = pd.Series("missing", index=df.index, dtype=object)
    valid = values.notna()
    sector = df["sector"].fillna("Unknown").astype(str)
    size = df["market_cap_segment"].fillna("unclassified").astype(str)
    # Assign whole peer groups in vectorized passes (O(n log n), not per-row O(n^2)).
    used = pd.Series(False, index=df.index)
    for _, idx in df[valid].groupby([sector[valid], size[valid]], dropna=False).groups.items():
        idx = list(idx)
        if len(idx) >= MIN_SECTOR_SIZE_PEERS:
            result.loc[idx] = _rank_pct(values.loc[idx], higher)
            method.loc[idx] = "sector_size"
            used.loc[idx] = True
    for _, idx in df[valid & ~used].groupby(size[valid & ~used], dropna=False).groups.items():
        idx = list(idx)
        if len(idx) >= MIN_SIZE_PEERS:
            result.loc[idx] = _rank_pct(values.loc[idx], higher)
            method.loc[idx] = "size_bucket_fallback"
            used.loc[idx] = True
    remaining = valid & ~used
    if int(remaining.sum()) > 0:
        # Compare fallback names against the complete valid market cross-section,
        # not merely against other fallback names (which would distort percentiles).
        market_percentiles = _rank_pct(values.loc[valid], higher)
        idx = list(df.index[remaining])
        result.loc[idx] = market_percentiles.loc[idx]
        method.loc[idx] = "whole_market_fallback" if int(valid.sum()) >= MIN_MARKET_PEERS else "small_sample_fallback"
    return result, method


def score_opportunities(metrics: pd.DataFrame, k: int = 20) -> pd.DataFrame:
    if metrics.empty:
        return metrics.copy()
    df = metrics.copy().reset_index(drop=True)
    if "market_cap_segment" not in df:
        df["market_cap_segment"] = "unclassified"
    if "sector" not in df:
        df["sector"] = "Unknown"
    # Accept legacy feature names from V0.1/V0.2 test fixtures and cached datasets.
    for legacy, current in {"return_20d": "return_21d", "return_60d": "return_63d"}.items():
        if current not in df and legacy in df:
            df[current] = df[legacy]
    method_cols = []
    for feature in WEIGHTS:
        if feature not in df:
            df[feature] = np.nan
        score_col = f"{feature}_percentile"
        method_col = f"{feature}_normalization_group"
        df[score_col], df[method_col] = _relative_percentile(df, feature)
        method_cols.append(method_col)
    weighted = pd.Series(0.0, index=df.index)
    available_weight = pd.Series(0.0, index=df.index)
    for feature, weight in WEIGHTS.items():
        col = f"{feature}_percentile"
        valid = df[col].notna()
        weighted.loc[valid] += df.loc[valid, col] * weight
        available_weight.loc[valid] += weight
    df["opportunity_score"] = weighted / available_weight.replace(0, np.nan) / 100.0
    df["score_coverage_pct"] = available_weight * 100.0
    # Backward-compatible aliases for V0.2 consumers and tests.
    for old, new in {"return_20d": "return_21d", "return_60d": "return_63d", "return_252d": "return_252d"}.items():
        source = f"{new}_normalization_group"
        if source in df:
            df[f"{old}_normalization_group"] = df[source]
            df[f"{old}_percentile"] = df.get(f"{new}_percentile")
    df["normalization_method"] = "sector+size; fallback size; fallback market"
    df["research_flags"] = df.apply(_flags, axis=1)
    df["rank"] = pd.Series(pd.NA, index=df.index, dtype="Int64")
    for _, indices in df.groupby("market_cap_segment", dropna=False).groups.items():
        group = df.loc[list(indices)].sort_values("opportunity_score", ascending=False, na_position="last")
        df.loc[group.index, "rank"] = range(1, len(group) + 1)
    return df.sort_values(["market_cap_segment", "rank", "opportunity_score"],
                          ascending=[True, True, False], na_position="last").reset_index(drop=True)


def _flags(row: pd.Series) -> str:
    flags = []
    if bool(row.get("breakout_55d", False)):
        flags.append("close_above_prior_55d_high")
    if pd.notna(row.get("volume_ratio")) and row["volume_ratio"] >= 1.5:
        flags.append("volume_above_1_5x_average")
    for horizon in (63, 252, 756):
        col = f"return_{horizon}d"
        if pd.notna(row.get(col)) and row[col] > 0:
            flags.append(f"positive_{horizon}d_momentum")
    return ";".join(flags) if flags else "no_positive_rule_flags"
