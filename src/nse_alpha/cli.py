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
from nse_alpha.analytics.quality import validate_price_data, market_breadth, sector_regime_analysis
from nse_alpha.analytics.fundamentals import fetch_financial_snapshots
from nse_alpha.analytics.backtest import run_point_in_time_backtest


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
    parser.add_argument("--financials", action="store_true", help="Fetch current financial-quality and valuation snapshots (vendor data; not historical PIT fundamentals)")
    parser.add_argument("--refresh-financials", action="store_true", help="Refresh current financial/valuation snapshots")
    parser.add_argument("--financial-workers", type=int, default=4)
    parser.add_argument("--pit-snapshots", default=None, help="Point-in-time signal CSV: as_of_date,symbol,score (plus optional factors)")
    parser.add_argument("--transaction-cost-bps", type=float, default=20, help="Estimated transaction cost per side in bps")
    parser.add_argument("--slippage-bps", type=float, default=10, help="Estimated slippage per side in bps")
    parser.add_argument("--portfolio-capital-cr", type=float, default=10.0, help="Assumed portfolio capital in INR crore for capacity checks")
    parser.add_argument("--max-participation", type=float, default=0.05, help="Maximum position as a fraction of 20-session average traded value")
    parser.add_argument("--rebalance-days", type=int, default=63, help="Holding period in trading sessions")
    parser.add_argument("--backtest-top-n", type=int, default=20, help="Number of top-scored stocks in each PIT portfolio")
    parser.add_argument("--stale-after-days", type=int, default=5, help="Flag symbols whose latest price is this many calendar days behind the latest dataset date")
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
    Path(args.output_dir).mkdir(parents=True, exist_ok=True)
    universe_path = Path(args.universe)
    if args.refresh_universe or args.refresh_metadata or not universe_path.exists():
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
    all_prices = load_price_csv(args.prices_csv) if args.prices_csv else fetch_yfinance(
        symbols, period=args.period, refresh=args.refresh_prices)
    # The current-universe screener uses eligible symbols only. PIT backtests retain
    # the full supplied price panel so archived/delisted symbols are not discarded.
    prices = all_prices[all_prices["symbol"].isin(symbols)].copy()
    if prices.empty:
        raise RuntimeError("No price rows matched the fundamental-screen survivors")
    prices, data_quality = validate_price_data(prices, stale_after_days=getattr(args, "stale_after_days", 5))
    data_quality.to_csv(Path(args.output_dir) / "price_data_quality.csv", index=False)
    flagged_prices = prices[prices["quality_flags"].ne("")].copy()
    flagged_prices.to_csv(Path(args.output_dir) / "price_anomalies.csv", index=False)
    # Invalid OHLC rows are excluded from calculations; large daily moves remain
    # flagged for corporate-action review rather than silently discarded.
    invalid_flags = "non_positive_close|negative_volume|high_below_low|open_above_high|open_below_low|close_above_high|close_below_low"
    invalid_mask = prices["quality_flags"].str.contains(invalid_flags, regex=True, na=False)
    prices = prices.loc[~invalid_mask].copy()
    metrics = build_metrics(prices, eligible)
    min_obs = int(args.min_history_years * 252)
    metrics["price_screen_status"] = "PASS"
    metrics["price_exclusion_reason"] = ""
    insufficient = metrics["price_observations"] < min_obs
    metrics.loc[insufficient, "price_screen_status"] = "EXCLUDED"
    metrics.loc[insufficient, "price_exclusion_reason"] = "insufficient_price_history"
    # Staleness is measured against the latest available date in the downloaded panel.
    latest_panel_date = pd.to_datetime(prices["date"]).max()
    staleness_asof = max(latest_panel_date.normalize(), pd.Timestamp.now().normalize())
    metrics["price_staleness_days"] = (staleness_asof - pd.to_datetime(metrics["price_history_end"], errors="coerce")).dt.days
    stale = metrics["price_staleness_days"] > getattr(args, "stale_after_days", 5)
    metrics.loc[stale, "price_screen_status"] = "EXCLUDED"
    metrics.loc[stale, "price_exclusion_reason"] = metrics.loc[stale, "price_exclusion_reason"].apply(lambda x: (x + ";" if x else "") + "stale_price_data")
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
    breadth = market_breadth(prices)
    breadth.to_csv(output / "market_breadth.csv", index=False)
    sector_table, regime_table = sector_regime_analysis(prices, eligible)
    sector_table.to_csv(output / "sector_analysis.csv", index=False)
    regime_table.to_csv(output / "market_regime.csv", index=False)
    # Current financial snapshots are kept separate from technical score. They are
    # not historical point-in-time fundamentals and do not alter the base ranking.
    financials = pd.DataFrame()
    if getattr(args, "financials", False) or getattr(args, "refresh_financials", False):
        financials = fetch_financial_snapshots(survivors["symbol"].tolist(), workers=getattr(args, "financial_workers", 4),
                                               refresh=getattr(args, "refresh_financials", False))
    if not financials.empty:
        financials.to_csv(output / "financial_quality_valuation.csv", index=False)
        ranked = ranked.merge(financials, on="symbol", how="left", suffixes=("", "_financial"))
        quality_cols = [c for c in ["roe_pct", "roa_pct", "net_debt_cr"] if c in ranked]
        valuation_cols = [c for c in ["pe_ratio", "price_to_book", "ev_to_ebitda", "price_to_sales"] if c in ranked]
        if quality_cols:
            q = pd.DataFrame(index=ranked.index)
            for c in quality_cols:
                q[c] = ranked[c].rank(pct=True, ascending=(c != "net_debt_cr"))
            ranked["financial_data_coverage_pct"] = 100 * ranked[quality_cols].notna().mean(axis=1)
            ranked["financial_quality_score"] = q.mean(axis=1) * 100
        if valuation_cols:
            v = pd.DataFrame(index=ranked.index)
            for c in valuation_cols:
                v[c] = ranked[c].rank(pct=True, ascending=False)
            ranked["valuation_attractiveness_percentile"] = v.mean(axis=1) * 100
        ranked.to_csv(output / "opportunity_ranking.csv", index=False)
        for segment in ("large_cap", "mid_cap", "small_cap", "unclassified"):
            ranked[ranked["market_cap_segment"].eq(segment)].to_csv(output / f"{segment}_ranking.csv", index=False)
            ranked[ranked["market_cap_segment"].eq(segment)].head(args.top_k).to_csv(output / f"{segment}_top_{args.top_k}.csv", index=False)
    if getattr(args, "pit_snapshots", None):
        backtest_prices, _ = validate_price_data(all_prices, stale_after_days=getattr(args, "stale_after_days", 5))
        invalid_backtest_rows = backtest_prices["quality_flags"].str.contains(invalid_flags, regex=True, na=False)
        backtest_prices = backtest_prices.loc[~invalid_backtest_rows].copy()
        run_point_in_time_backtest(args.pit_snapshots, backtest_prices, output,
                                   transaction_cost_bps=getattr(args, "transaction_cost_bps", 20),
                                   slippage_bps=getattr(args, "slippage_bps", 10),
                                   max_participation=getattr(args, "max_participation", 0.05),
                                   portfolio_capital_cr=getattr(args, "portfolio_capital_cr", 10.0),
                                   rebalance_days=getattr(args, "rebalance_days", 63),
                                   top_n=getattr(args, "backtest_top_n", 20))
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
