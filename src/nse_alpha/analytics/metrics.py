"""Cross-sectional and per-stock metrics. Returns are decimal fractions."""
from __future__ import annotations
import numpy as np
import pandas as pd
from nse_alpha.algorithms.dynamic import lis_length
from nse_alpha.algorithms.heaps import MedianFinder


def build_metrics(prices: pd.DataFrame, universe: pd.DataFrame,
                  short: int = 21, medium: int = 63, long: int = 252,
                  volume_window: int = 20, breakout_window: int = 55) -> pd.DataFrame:
    rows: list[dict] = []
    for symbol, group in prices.groupby("symbol"):
        g = group.sort_values("date").drop_duplicates("date", keep="last")
        close = g["close"].astype(float).dropna()
        if len(close) < 2:
            continue
        returns = close.pct_change().dropna()
        latest = float(close.iloc[-1])
        def period_return(days: int) -> float:
            return float(close.iloc[-1] / close.iloc[-days - 1] - 1) if len(close) > days else float("nan")
        vol = g["volume"].astype(float) if "volume" in g else pd.Series(dtype=float)
        avg_vol = float(vol.tail(volume_window).mean()) if len(vol) else float("nan")
        current_vol = float(vol.iloc[-1]) if len(vol) else float("nan")
        traded_value = (g["close"].astype(float) * vol).tail(volume_window) if len(vol) else pd.Series(dtype=float)
        avg_traded_value_cr = float(traded_value.mean() / 1e7) if len(traded_value) else float("nan")
        prior = close.iloc[-breakout_window-1:-1]
        prior_high = float(prior.max()) if len(prior) == breakout_window else float("nan")
        drawdown = close / close.cummax() - 1
        daily_std = float(returns.std(ddof=1)) if len(returns) > 1 else float("nan")
        annual_vol = daily_std * np.sqrt(252) if np.isfinite(daily_std) else float("nan")
        rows.append({
            "symbol": symbol, "price_history_start": pd.Timestamp(g["date"].min()).date().isoformat(),
            "price_history_end": pd.Timestamp(g["date"].max()).date().isoformat(),
            "price_observations": int(len(close)), "latest_close": latest,
            "return_21d": period_return(21), "return_63d": period_return(63),
            "return_126d": period_return(126), "return_252d": period_return(252),
            "return_756d": period_return(756), "avg_volume_20d": avg_vol,
            "latest_volume": current_vol,
            "volume_ratio": current_vol / avg_vol if avg_vol and np.isfinite(avg_vol) else float("nan"),
            "avg_traded_value_cr_20d": avg_traded_value_cr,
            "prior_55d_high": prior_high,
            "breakout_55d": bool(np.isfinite(prior_high) and latest > prior_high),
            "annualized_volatility": annual_vol,
            "max_drawdown_observed": float(drawdown.min()),
            "positive_day_ratio": float((returns > 0).mean()) if len(returns) else float("nan"),
            "uptrend_lis_20d": lis_length(close.tail(20).tolist()),
            "return_skew_1y": float(returns.tail(252).skew()) if len(returns.tail(252)) > 2 else float("nan"),
        })
    metrics = pd.DataFrame(rows)
    if metrics.empty:
        return metrics
    return metrics.merge(universe, on="symbol", how="left", validate="one_to_one")


def cross_sectional_median(prices: pd.DataFrame) -> pd.DataFrame:
    pivot = prices.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()
    daily_returns = pivot.pct_change(fill_method=None)
    rows = []
    for date, values in daily_returns.iterrows():
        finder = MedianFinder()
        for value in values.dropna().tolist():
            finder.add_num(float(value))
        rows.append({"date": date, "median_daily_return": finder.find_median() if len(finder) else np.nan,
                     "stocks_with_returns": len(finder)})
    return pd.DataFrame(rows)
