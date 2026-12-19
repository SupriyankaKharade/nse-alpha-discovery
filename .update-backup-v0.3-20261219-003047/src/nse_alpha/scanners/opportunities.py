"""Sector- and market-cap-relative percentile research scoring."""
from __future__ import annotations

import numpy as np
import pandas as pd
from nse_alpha.algorithms.heaps import top_k

# Weights sum to 1.0. Returns and consistency reward strength; risk measures
# reward lower volatility / less severe drawdowns. These are research heuristics,
# not fitted or validated predictive coefficients.
WEIGHTS = {
    "return_20d": 0.10,
    "return_60d": 0.15,
    "return_252d": 0.20,
    "volume_ratio": 0.10,
    "positive_day_ratio": 0.10,
    "annualized_volatility": 0.15,
    "max_drawdown_observed": 0.10,
    "uptrend_lis_20d": 0.10,
}
LOWER_IS_BETTER = {"annualized_volatility", "max_drawdown_observed"}
MIN_PEER_GROUP = 5


def _percentile(values: pd.Series, higher_is_better: bool = True) -> pd.Series:
    numeric = pd.to_numeric(values, errors="coerce")
    ranks = numeric.rank(method="average", pct=True, ascending=higher_is_better)
    return ranks * 100.0


def _relative_percentile(df: pd.DataFrame, column: str) -> tuple[pd.Series, pd.Series]:
    """Use sector+size peers, then size peers, then whole-universe fallback."""
    higher = column not in LOWER_IS_BETTER
    output = pd.Series(np.nan, index=df.index, dtype=float)
    method = pd.Series("missing", index=df.index, dtype=object)
    valid = pd.to_numeric(df[column], errors="coerce").notna()
    sector_key = df["sector"].fillna("Unknown").astype(str)
    size_key = df["market_cap_segment"].fillna("unclassified").astype(str)

    for idx in df.index[valid]:
        sector_mask = valid & sector_key.eq(sector_key.loc[idx]) & size_key.eq(size_key.loc[idx])
        size_mask = valid & size_key.eq(size_key.loc[idx])
        if int(sector_mask.sum()) >= MIN_PEER_GROUP:
            peers, label = sector_mask, "sector_size"
        elif int(size_mask.sum()) >= MIN_PEER_GROUP:
            peers, label = size_mask, "size_bucket_fallback"
        else:
            peers, label = valid, "market_fallback"
        output.loc[idx] = _percentile(df.loc[peers, column], higher).loc[idx]
        method.loc[idx] = label
    return output, method


def score_opportunities(metrics: pd.DataFrame, k: int = 20) -> pd.DataFrame:
    if metrics.empty:
        return metrics.copy()
    df = metrics.copy().reset_index(drop=True)
    if "market_cap_segment" not in df:
        df["market_cap_segment"] = "unclassified"
    if "sector" not in df:
        df["sector"] = "Unknown"

    percentile_columns = []
    methods = []
    for feature in WEIGHTS:
        if feature not in df:
            df[feature] = np.nan
        score_col = f"{feature}_percentile"
        method_col = f"{feature}_normalization_group"
        df[score_col], method = _relative_percentile(df, feature)
        df[method_col] = method
        percentile_columns.append(score_col)
        methods.append(method)

    # Missing features are excluded from the numerator and denominator rather
    # than being silently treated as zero. Scores remain on a 0-100 scale.
    weighted = pd.Series(0.0, index=df.index)
    available_weight = pd.Series(0.0, index=df.index)
    for feature, weight in WEIGHTS.items():
        col = f"{feature}_percentile"
        present = df[col].notna()
        weighted.loc[present] += df.loc[present, col] * weight
        available_weight.loc[present] += weight
    df["opportunity_score"] = (weighted / available_weight.replace(0, np.nan)) / 100.0
    df["score_coverage_pct"] = available_weight * 100.0
    df["normalization_method"] = "sector+size percentile; fallback to size then market"
    df["research_flags"] = df.apply(_flags, axis=1)

    df["rank"] = pd.Series(pd.NA, index=df.index, dtype="Int64")
    for _, indices in df.groupby("market_cap_segment", dropna=False).groups.items():
        group = df.loc[list(indices)].sort_values("opportunity_score", ascending=False, na_position="last")
        df.loc[group.index, "rank"] = range(1, len(group) + 1)
    return df.sort_values(["market_cap_segment", "rank", "opportunity_score"],
                          ascending=[True, True, False], na_position="last").reset_index(drop=True)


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
