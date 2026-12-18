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
        lines += [f"Companies analysed: **{len(metrics)}**", "", "## Highest-ranked research candidates", "",
                  latest[["rank", "symbol", "company_name", "opportunity_score", "research_flags"]].to_markdown(index=False), ""]
    if not breadth.empty:
        last = breadth.iloc[-1]
        lines += ["## Latest market breadth", "",
                  f"Date: **{pd.Timestamp(last['date']).date()}**  ",
                  f"Cross-sectional median daily return: **{last['median_daily_return']:.4%}**  ",
                  f"Stocks with returns: **{int(last['stocks_with_returns'])}**", ""]
    lines += ["## Interpretation guardrails", "",
              "- Scores rank the supplied universe; they are not expected returns.",
              "- Promoter holding and market-cap inputs must be refreshed from dated filings/data.",
              "- Validate any strategy with point-in-time data, costs, liquidity and out-of-sample tests.", ""]
    report.write_text("\n".join(lines), encoding="utf-8")
    return report
