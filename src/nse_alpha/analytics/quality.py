"""Price-data validation, market breadth, sector and regime diagnostics."""
from __future__ import annotations
import numpy as np
import pandas as pd


def validate_price_data(prices: pd.DataFrame, stale_after_days: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = prices.copy()
    for c in ("open", "high", "low", "close", "volume"):
        if c not in df: df[c] = np.nan
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()
    df = df.dropna(subset=["date", "symbol", "close"]).sort_values(["symbol", "date"])
    df["quality_flags"] = ""
    def add(mask, flag):
        df.loc[mask, "quality_flags"] = df.loc[mask, "quality_flags"].map(lambda x: f"{x};{flag}".strip(";"))
    add(df["close"] <= 0, "non_positive_close")
    add(df["volume"].fillna(0) < 0, "negative_volume")
    add(df["high"].notna() & df["low"].notna() & (df["high"] < df["low"]), "high_below_low")
    add(df["open"].notna() & df["high"].notna() & (df["open"] > df["high"]), "open_above_high")
    add(df["open"].notna() & df["low"].notna() & (df["open"] < df["low"]), "open_below_low")
    add(df["close"].notna() & df["high"].notna() & (df["close"] > df["high"]), "close_above_high")
    add(df["close"].notna() & df["low"].notna() & (df["close"] < df["low"]), "close_below_low")
    prev = df.groupby("symbol")["close"].shift(1)
    daily = df["close"] / prev - 1
    add(daily.abs() > 0.35, "absolute_daily_move_gt_35pct_review_corporate_action")
    df["daily_return"] = daily
    latest = df.groupby("symbol")["date"].max()
    # Compare with today's date as well as the latest row: otherwise an entirely
    # stale cache could look fresh simply because every symbol stopped together.
    asof = max(df["date"].max().normalize(), pd.Timestamp.now().normalize())
    age = (asof - latest).dt.days
    summary = df.groupby("symbol").agg(first_date=("date", "min"), last_date=("date", "max"), observations=("close", "count"), flagged_rows=("quality_flags", lambda s: int(s.ne("").sum())))
    summary["calendar_age_days"] = (summary["last_date"] - summary["first_date"]).dt.days
    summary["stale_price"] = (asof - summary["last_date"]).dt.days > stale_after_days
    summary["history_complete_5y"] = summary["observations"] >= 1260
    summary = summary.reset_index()
    return df, summary


def market_breadth(prices: pd.DataFrame) -> pd.DataFrame:
    pivot = prices.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()
    returns = pivot.pct_change(fill_method=None)
    rows=[]
    for date, values in returns.iterrows():
        v=values.dropna()
        rows.append({"date":date,"median_daily_return":float(v.median()) if len(v) else np.nan,
                     "stocks_with_returns":int(len(v)),"advancers":int((v>0).sum()),
                     "decliners":int((v<0).sum()),"unchanged":int((v==0).sum()),
                     "advance_decline_ratio":float((v>0).sum()/max((v<0).sum(),1))})
    out=pd.DataFrame(rows)
    return out[out["stocks_with_returns"]>0].reset_index(drop=True)


def sector_regime_analysis(prices: pd.DataFrame, universe: pd.DataFrame) -> tuple[pd.DataFrame,pd.DataFrame]:
    p=prices.sort_values(["symbol","date"]).copy()
    p["ret_21d"]=p.groupby("symbol")["close"].transform(lambda s:s.pct_change(21))
    p["ret_63d"]=p.groupby("symbol")["close"].transform(lambda s:s.pct_change(63))
    latest=p.sort_values("date").groupby("symbol").tail(1).merge(universe[["symbol","sector","market_cap_segment"]],on="symbol",how="left")
    sector=latest.groupby("sector",dropna=False).agg(stocks=("symbol","nunique"),median_return_21d=("ret_21d","median"),median_return_63d=("ret_63d","median"),positive_21d_pct=("ret_21d",lambda s:100*(s>0).mean()),positive_63d_pct=("ret_63d",lambda s:100*(s>0).mean())).reset_index().sort_values("median_return_63d",ascending=False)
    # Broad-market regime is descriptive, based on median constituent returns.
    breadth=market_breadth(prices)
    regime=breadth.copy()
    regime["regime"] = np.select([regime["median_daily_return"]>0.002,regime["median_daily_return"]< -0.002],["positive_breadth_day","negative_breadth_day"],default="flat_breadth_day")
    regime["advance_decline_pct"] = 100*regime["advancers"]/(regime["advancers"]+regime["decliners"]).replace(0,np.nan)
    return sector,regime
