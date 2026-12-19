"""NSE Alpha Discovery CLI: full universe -> elimination -> metrics -> ranking."""
from __future__ import annotations
import argparse
import logging
from pathlib import Path
import pandas as pd
from nse_alpha.data.universe import load_universe, screen_universe
from nse_alpha.data.universe_builder import build_nse_universe
from nse_alpha.data.prices import load_price_csv, fetch_yfinance
from nse_alpha.analytics.metrics import build_metrics, cross_sectional_median
from nse_alpha.scanners.opportunities import score_opportunities
from nse_alpha.reporting.reports import write_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nse-alpha", description="Full-universe NSE quantitative research screener")
    parser.add_argument("--universe", default="data/raw/universe.csv", help="Full NSE universe CSV; auto-created from NSE master if missing")
    parser.add_argument("--refresh-universe", action="store_true", help="Refresh official NSE equity master")
    parser.add_argument("--refresh-metadata", action="store_true", help="Re-fetch Yahoo metadata for all symbols (slow; rate limits possible)")
    parser.add_argument("--metadata-workers", type=int, default=4)
    parser.add_argument("--amfi-ranks", default=None, help="Optional official AMFI CSV with symbol,market_cap_rank")
    parser.add_argument("--prices-csv", default=None, help="Local OHLCV CSV instead of Yahoo Finance")
    parser.add_argument("--period", default="10y", help="Yahoo Finance lookback; default 10y")
    parser.add_argument("--refresh-prices", action="store_true", help="Discard price cache and redownload history")
    parser.add_argument("--min-market-cap-cr", type=float, default=0,
                        help="Minimum market cap in INR crore; 0 keeps all sizes")
    parser.add_argument("--min-promoter-holding", type=float, default=0,
                        help="Minimum promoter holding %; 0 disables this filter (Yahoo does not supply promoter data)")
    parser.add_argument("--min-history-years", type=float, default=5,
                        help="Minimum daily observations equivalent to this many trading years")
    parser.add_argument("--min-avg-traded-value-cr", type=float, default=0.5,
                        help="Minimum 20-session average traded value in INR crore; 0 disables liquidity filter")
    parser.add_argument("--min-score-coverage", type=float, default=70,
                        help="Minimum available scoring weight percentage")
    parser.add_argument("--top-k", type=int, default=20, help="Top candidates per market-cap segment in top_k files")
    parser.add_argument("--output-dir", default="outputs/reports")
    return parser


def _apply_amfi_ranks(universe: pd.DataFrame, path: str | None) -> pd.DataFrame:
    if not path:
        return universe
    ranks = pd.read_csv(path)
    ranks.columns = [str(c).strip().lower() for c in ranks.columns]
    if not {"symbol", "market_cap_rank"}.issubset(ranks.columns):
        raise ValueError("AMFI ranks CSV must contain symbol and market_cap_rank columns")
    ranks["symbol"] = ranks["symbol"].astype(str).str.upper().str.strip()
    ranks["market_cap_rank"] = pd.to_numeric(ranks["market_cap_rank"], errors="coerce")
    if ranks["market_cap_rank"].isna().any():
        raise ValueError("AMFI ranks CSV contains invalid ranks")
    out = universe.drop(columns=["market_cap_rank"], errors="ignore").merge(
        ranks[["symbol", "market_cap_rank"]].drop_duplicates("symbol"), on="symbol", how="left")
    out["market_cap_rank_source"] = out["market_cap_rank"].notna().map(
        {True: "official_amfi_input", False: "estimated_full_nse_market_cap"})
    # Missing symbols remain unclassified; do not mix official ranks with a second
    # independently ranked subset, which would create duplicate/incomparable ranks.
    return out


def run(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    universe_path = Path(args.universe)
    if args.refresh_universe or not universe_path.exists():
        build_nse_universe(universe_path, workers=args.metadata_workers,
                           refresh_metadata=args.refresh_metadata)
    universe = load_universe(universe_path)
    universe = _apply_amfi_ranks(universe, args.amfi_ranks)
    # Reclassify from official AMFI ranks / full-universe current cap ranks before filters.
    from nse_alpha.data.universe import classify_market_cap
    universe = classify_market_cap(universe)
    logging.info("Full input universe: %d securities", len(universe))
    logging.info("Full-universe cap buckets: %s", universe["market_cap_segment"].value_counts().to_dict())
    eligible, fundamental_excluded = screen_universe(
        universe, args.min_market_cap_cr, args.min_promoter_holding)
    logging.info("After fundamental screen: %d eligible | %d excluded", len(eligible), len(fundamental_excluded))
    if eligible.empty:
        fundamental_excluded.to_csv(Path(args.output_dir) / "screening_audit.csv", index=False)
        logging.warning("No securities pass the configured fundamental filters")
        return 0
    symbols = eligible["symbol"].tolist()
    prices = load_price_csv(args.prices_csv) if args.prices_csv else fetch_yfinance(
        symbols, period=args.period, refresh=args.refresh_prices)
    prices = prices[prices["symbol"].isin(symbols)].copy()
    if prices.empty:
        raise RuntimeError("No price rows matched the fundamental-screen survivors")
    metrics = build_metrics(prices, eligible)
    min_obs = int(args.min_history_years * 252)
    metrics["price_screen_status"] = "PASS"
    metrics["price_exclusion_reason"] = ""
    insufficient = metrics["price_observations"] < min_obs
    metrics.loc[insufficient, "price_screen_status"] = "EXCLUDED"
    metrics.loc[insufficient, "price_exclusion_reason"] = "insufficient_price_history"
    low_liquidity = metrics["avg_traded_value_cr_20d"].fillna(0) < args.min_avg_traded_value_cr
    metrics.loc[low_liquidity, "price_screen_status"] = "EXCLUDED"
    metrics.loc[low_liquidity, "price_exclusion_reason"] = metrics.loc[low_liquidity, "price_exclusion_reason"].apply(
        lambda x: (x + ";" if x else "") + "below_minimum_average_traded_value")
    missing_metrics_symbols = set(symbols) - set(metrics["symbol"])
    no_prices = eligible[eligible["symbol"].isin(missing_metrics_symbols)].copy()
    no_prices["price_screen_status"] = "EXCLUDED"
    no_prices["price_exclusion_reason"] = "no_price_history_returned"
    price_excluded = metrics[metrics["price_screen_status"].eq("EXCLUDED")].copy()
    survivors = metrics[metrics["price_screen_status"].eq("PASS")].copy()
    logging.info("After price/history/liquidity screen: %d eligible | %d excluded", len(survivors), len(price_excluded) + len(no_prices))
    ranked = score_opportunities(survivors)
    low_coverage = ranked["score_coverage_pct"].fillna(0) < args.min_score_coverage
    ranked.loc[low_coverage, "final_screen_status"] = "EXCLUDED"
    ranked.loc[low_coverage, "final_exclusion_reason"] = "insufficient_scoring_feature_coverage"
    coverage_excluded = ranked[low_coverage].copy()
    ranked = ranked[~low_coverage].copy()
    ranked["rank"] = pd.Series(pd.NA, index=ranked.index, dtype="Int64")
    for _, idx in ranked.groupby("market_cap_segment", dropna=False).groups.items():
        ordered = ranked.loc[list(idx)].sort_values("opportunity_score", ascending=False).index
        ranked.loc[ordered, "rank"] = range(1, len(ordered) + 1)
    ranked["final_screen_status"] = "PASS"
    ranked["final_exclusion_reason"] = ""

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    fundamental_excluded.to_csv(output / "fundamental_exclusions.csv", index=False)
    price_excluded.to_csv(output / "price_exclusions.csv", index=False)
    no_prices.to_csv(output / "no_price_history.csv", index=False)
    coverage_excluded.to_csv(output / "score_coverage_exclusions.csv", index=False)
    audit_parts = []
    if not fundamental_excluded.empty:
        audit_parts.append(fundamental_excluded.assign(screen_stage="fundamental"))
    if not price_excluded.empty:
        audit_parts.append(price_excluded.assign(screen_stage="price_history_liquidity"))
    if not no_prices.empty:
        audit_parts.append(no_prices.assign(screen_stage="price_history_liquidity"))
    if not coverage_excluded.empty:
        audit_parts.append(coverage_excluded.assign(screen_stage="score_coverage"))
    if not ranked.empty:
        audit_parts.append(ranked.assign(screen_stage="ranked"))
    audit = pd.concat(audit_parts, ignore_index=True, sort=False) if audit_parts else pd.DataFrame()
    audit.to_csv(output / "screening_audit.csv", index=False)
    ranked.to_csv(output / "opportunity_ranking.csv", index=False)
    for segment in ("large_cap", "mid_cap", "small_cap", "unclassified"):
        group = ranked[ranked["market_cap_segment"].eq(segment)] if not ranked.empty else pd.DataFrame()
        group.to_csv(output / f"{segment}_ranking.csv", index=False)
        group.head(args.top_k).to_csv(output / f"{segment}_top_{args.top_k}.csv", index=False)
    breadth = cross_sectional_median(prices)
    breadth.to_csv(output / "market_breadth.csv", index=False)
    report = write_report(ranked, breadth, output, full_universe_count=len(universe),
                          fundamental_excluded=fundamental_excluded,
                          price_excluded_count=len(price_excluded) + len(no_prices),
                          coverage_excluded_count=len(coverage_excluded), period=args.period,
                          min_history_years=args.min_history_years)
    logging.info("Final ranked candidates by segment: %s", ranked.groupby("market_cap_segment").size().to_dict() if not ranked.empty else {})
    print(f"\nCompleted. NSE input: {len(universe)} | ranked: {len(ranked)} | audit: {output / 'screening_audit.csv'} | report: {report}")
    return 0


def main() -> None:
    raise SystemExit(run(build_parser().parse_args()))

if __name__ == "__main__":
    main()
