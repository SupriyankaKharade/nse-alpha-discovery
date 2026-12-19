from __future__ import annotations
from pathlib import Path
import pandas as pd


def write_report(metrics: pd.DataFrame, breadth: pd.DataFrame, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = out / "latest_report.md"
    is_sample = (not metrics.empty and "source" in metrics.columns and
                 metrics["source"].astype(str).str.contains("illustrative_sample", case=False).any())
    lines = ["# NSE Alpha Discovery – Research Snapshot", ""]
    if is_sample:
        lines += ["> **DEMO ONLY: illustrative sample data. Not real market results.**", ""]
    lines += ["> Research screening output only. Not investment advice or a buy/sell signal.", ""]
    if metrics.empty:
        lines += ["No qualifying price observations were available."]
    else:
        latest = metrics.sort_values("opportunity_score", ascending=False).head(10)
        lines += [f"Companies analysed: **{len(metrics)}**", ""]
        if {"price_history_start", "price_history_end"}.issubset(metrics.columns):
            starts = pd.to_datetime(metrics["price_history_start"], errors="coerce").dropna()
            ends = pd.to_datetime(metrics["price_history_end"], errors="coerce").dropna()
            if not starts.empty and not ends.empty:
                lines += [f"Price history covered: **{starts.min().date()} to {ends.max().date()}** (actual available data)", ""]
        if "market_cap_segment" in metrics:
            lines += ["## Coverage by market-cap segment", "",
                      metrics["market_cap_segment"].value_counts().rename_axis("segment").reset_index(name="companies").to_markdown(index=False), ""]
        lines += ["## Highest-ranked research candidates (separate rank within each size segment)", "",
                  latest[[c for c in ["market_cap_segment", "rank", "symbol", "company_name", "opportunity_score", "score_coverage_pct", "research_flags"] if c in latest]].to_markdown(index=False), ""]
        lines += ["## Scoring methodology", "",
                  "- Composite score is on a 0–1 relative percentile scale, not an expected return.",
                  "- Features are percentile-ranked within sector and market-cap segment where at least 5 peers are available.",
                  "- Small peer groups fall back to the same size segment, then the full eligible universe.",
                  "- Missing features are excluded and remaining weights are renormalised; see score_coverage_pct.", ""]
    if not breadth.empty:
        last = breadth.iloc[-1]
        lines += ["## Latest market breadth", "",
                  f"Date: **{pd.Timestamp(last['date']).date()}**  ",
                  f"Cross-sectional median daily return: **{last['median_daily_return']:.4%}**  ",
                  f"Stocks with returns: **{int(last['stocks_with_returns'])}**", ""]
    lines += ["## Interpretation guardrails", "",
              "- Historical price lookback is controlled by --period (default 5y); local CSV runs use only dates present in that CSV.",
              "- Scores rank the supplied universe; they are not expected returns.",
              "- Promoter holding and market-cap inputs must be refreshed from dated filings/data.",
              "- Validate any strategy with point-in-time data, costs, liquidity and out-of-sample tests.", ""]
    report.write_text("\n".join(lines), encoding="utf-8")
    return report
