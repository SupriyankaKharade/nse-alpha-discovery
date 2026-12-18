"""Command-line entry point."""
from __future__ import annotations
import argparse
import logging
from pathlib import Path
import pandas as pd
from nse_alpha.data.universe import load_universe, filter_universe
from nse_alpha.data.prices import load_price_csv, fetch_yfinance
from nse_alpha.analytics.metrics import build_metrics, cross_sectional_median
from nse_alpha.scanners.opportunities import score_opportunities
from nse_alpha.reporting.reports import write_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nse-alpha", description="NSE DSA-powered research screener")
    parser.add_argument("--universe", default="data/sample/universe.csv", help="CSV with market cap and promoter holding")
    parser.add_argument("--prices-csv", default=None, help="Use local OHLCV CSV instead of Yahoo Finance")
    parser.add_argument("--period", default="2y", help="Yahoo Finance period, e.g. 1y, 2y, 5y")
    parser.add_argument("--min-market-cap-cr", type=float, default=5000)
    parser.add_argument("--min-promoter-holding", type=float, default=40)
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--output-dir", default="outputs/reports")
    return parser


def run(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    universe = filter_universe(load_universe(args.universe), args.min_market_cap_cr,
                              args.min_promoter_holding)
    if universe.empty:
        logging.warning("No companies pass the configured filters.")
        return 0
    symbols = universe["symbol"].tolist()
    logging.info("Filtered universe: %d symbols", len(symbols))
    prices = load_price_csv(args.prices_csv) if args.prices_csv else fetch_yfinance(symbols, period=args.period)
    prices = prices[prices["symbol"].isin(symbols)].copy()
    if prices.empty:
        raise RuntimeError("No price rows matched the filtered universe")
    metrics = build_metrics(prices, universe)
    ranked = score_opportunities(metrics, args.top_k)
    breadth = cross_sectional_median(prices)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    ranked.to_csv(output / "opportunity_ranking.csv", index=False)
    breadth.to_csv(output / "market_breadth.csv", index=False)
    report = write_report(ranked, breadth, output)
    logging.info("Wrote %s", report)
    print(f"\nCompleted. Candidates: {len(ranked)} | Report: {report}")
    return 0


def main() -> None:
    args = build_parser().parse_args()
    raise SystemExit(run(args))

if __name__ == "__main__":
    main()
