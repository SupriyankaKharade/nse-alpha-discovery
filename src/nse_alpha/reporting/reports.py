from __future__ import annotations
from pathlib import Path
import pandas as pd


def write_report(metrics: pd.DataFrame, breadth: pd.DataFrame, output_dir: str | Path,
                 full_universe_count: int | None = None, fundamental_excluded: pd.DataFrame | None = None,
                 price_excluded_count: int = 0, coverage_excluded_count: int = 0,
                 period: str = "10y", min_history_years: float = 5) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = out / "latest_report.md"
    is_sample = (not metrics.empty and "source" in metrics.columns and
                 metrics["source"].astype(str).str.contains("illustrative_sample", case=False).any())
    lines = ["# NSE Alpha Discovery – Full-Universe Research Snapshot", "",
             "> Research screening output only. Not investment advice or a buy/sell signal.", ""]
    if is_sample:
        lines += ["> **DEMO ONLY: illustrative sample data. Not real market results.**", ""]
    if full_universe_count is not None:
        lines += [f"NSE input securities: **{full_universe_count:,}**", "",
                  f"Fundamental exclusions: **{len(fundamental_excluded) if fundamental_excluded is not None else 0:,}**", "",
                  f"Price/history/liquidity exclusions: **{price_excluded_count:,}**", "",
                  f"Score-coverage exclusions: **{coverage_excluded_count:,}**", ""]
    if metrics.empty:
        lines += ["No securities survived all configured screens.", ""]
    else:
        lines += [f"Final ranked candidates: **{len(metrics):,}**", ""]
        if {"price_history_start", "price_history_end"}.issubset(metrics.columns):
            starts = pd.to_datetime(metrics["price_history_start"], errors="coerce").dropna()
            ends = pd.to_datetime(metrics["price_history_end"], errors="coerce").dropna()
            if not starts.empty and not ends.empty:
                lines += [f"Observed price range: **{starts.min().date()} to {ends.max().date()}**", ""]
        if "market_cap_segment" in metrics:
            lines += ["## Ranked coverage by market-cap segment", "",
                      metrics["market_cap_segment"].value_counts().rename_axis("segment").reset_index(name="ranked_companies").to_markdown(index=False), ""]
        lines += ["## Top candidates per segment", ""]
        for segment in ("large_cap", "mid_cap", "small_cap", "unclassified"):
            group = metrics[metrics["market_cap_segment"].eq(segment)].sort_values("rank").head(10)
            if not group.empty:
                lines += [f"### {segment.replace('_', ' ').title()}", "",
                          group[[c for c in ["rank", "symbol", "company_name", "sector", "opportunity_score", "score_coverage_pct", "research_flags"] if c in group]].to_markdown(index=False), ""]
    lines += ["## Pipeline and methodology", "",
              "1. Download the NSE equity-segment security master (series EQ).",
              "2. Enrich the full list with market-cap and sector metadata; missing metadata is excluded and audited.",
              "3. Apply configurable fundamental filters before requesting price history.",
              "4. Apply minimum historical coverage and average traded-value filters.",
              "5. Calculate multi-horizon momentum, risk, liquidity and consistency features.",
              "6. Rank separately within large-, mid- and small-cap groups; use sector+size percentiles when peer count permits.",
              "7. Save exclusion ledgers so every eliminated symbol has a reason.",
              "8. Validate OHLCV integrity, stale prices, extreme moves and per-symbol history coverage.",
              "9. Summarize sector strength and market breadth regimes; current financial snapshots are optional and separate from technical ranking.", "",
              f"Yahoo Finance price lookback requested: **{period}**; minimum history: **{min_history_years} trading years**.",
              "Market-cap ranks are estimated from the full NSE universe unless an official AMFI rank CSV is supplied.",
              "Yahoo Finance is an unofficial data source; validate critical fields against exchange/company filings.",
              "Yahoo insider ownership is not treated as promoter holding. Promoter filter is disabled unless reliable promoter data is supplied.",
              "Composite scores are heuristic cross-sectional percentiles, not forecasts or expected returns.",
              "No strategy claim is valid without point-in-time backtests, delisted-security handling, transaction costs, slippage, capacity and walk-forward validation.", ""]
    if not breadth.empty:
        valid_breadth = breadth[breadth["stocks_with_returns"].fillna(0) > 0]
        last = valid_breadth.iloc[-1] if not valid_breadth.empty else None
        if last is not None:
            lines += ["## Latest market breadth", "",
                      f"Date: **{pd.Timestamp(last['date']).date()}**  ",
                      f"Cross-sectional median daily return: **{last['median_daily_return']:.4%}**  ",
                      f"Stocks with returns: **{int(last['stocks_with_returns'])}**", ""]
    if not metrics.empty and "financial_data_coverage_pct" in metrics:
        lines += ["## Current financial snapshot coverage", "",
                  "Financial-quality and valuation fields are current vendor snapshots, not historical point-in-time fundamentals.",
                  f"Median financial field coverage: **{metrics['financial_data_coverage_pct'].median():.1f}%**", ""]
    lines += ["## Data integrity and backtest caveats", "",
              "Current constituents create survivorship bias; Yahoo Finance metadata/fundamentals are unofficial and may be incomplete or revised.",
              "The point-in-time backtest requires genuinely dated historical signal snapshots. Historical constituent membership, delisting returns, corporate actions and execution-grade capacity data must be supplied separately.", ""]
    report.write_text("\n".join(lines), encoding="utf-8")
    return report
