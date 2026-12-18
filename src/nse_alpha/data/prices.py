"""Historical price adapters. yfinance is an unofficial, best-effort source."""
from __future__ import annotations
from pathlib import Path
import pandas as pd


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


def fetch_yfinance(symbols: list[str], period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """Fetch NSE tickers using Yahoo Finance's .NS suffix.

    This endpoint is not an official NSE feed and can throttle, change or fail.
    """
    import yfinance as yf
    frames: list[pd.DataFrame] = []
    for symbol in symbols:
        ticker = f"{symbol}.NS"
        try:
            raw = yf.download(ticker, period=period, interval=interval,
                              auto_adjust=True, progress=False, threads=False)
            if raw.empty:
                continue
            if isinstance(raw.columns, pd.MultiIndex):
                raw.columns = raw.columns.get_level_values(0)
            raw = raw.reset_index()
            date_col = "Date" if "Date" in raw else "Datetime"
            raw = raw.rename(columns={date_col: "date", "Open": "open", "High": "high",
                                      "Low": "low", "Close": "close", "Volume": "volume"})
            raw["symbol"] = symbol
            frames.append(raw[[c for c in ["date", "symbol", "open", "high", "low", "close", "volume"] if c in raw]])
        except Exception as exc:  # provider errors are isolated per ticker
            print(f"WARNING: price fetch failed for {ticker}: {exc}")
    if not frames:
        raise RuntimeError("No price data returned. Use --prices-csv or retry later.")
    result = pd.concat(frames, ignore_index=True)
    result["date"] = pd.to_datetime(result["date"])
    return result.sort_values(["symbol", "date"])
