# NSE Alpha Discovery — V0.3 Full-Universe Research Engine

A free-first NSE quantitative research pipeline. It is a **screening and research tool**, not a return predictor or buy/sell system.

## V0.3 architecture

The pipeline now follows an auditable elimination-first process:

1. Download the NSE equity-segment security master (EQ series) and NSE SME list.
2. Exclude obvious non-common-equity instruments from the master list.
3. Enrich the complete symbol list with Yahoo Finance sector and market-cap metadata. Metadata is cached so subsequent runs fetch only new symbols unless explicitly refreshed.
4. Classify the complete universe before applying filters. Official AMFI ranks can be supplied; otherwise the system uses an explicitly labelled current-market-cap estimate across the complete downloaded universe.
5. Apply market-cap and promoter-holding filters. Defaults are disabled so small caps are not removed by a large minimum market-cap threshold. Yahoo insider ownership is **not** treated as promoter holding.
6. Download 10 years of adjusted daily prices in chunks, with an incremental local CSV cache.
7. Eliminate securities with insufficient price history or insufficient average traded value.
8. Compute multi-horizon momentum, risk, liquidity and trend features; exclude low feature-coverage names.
9. Rank independently within large-, mid- and small-cap universes, using sector+size percentile normalization where there are enough peers.
10. Write a screening audit with explicit exclusion reasons.

## Setup

Python 3.10+ is required. From the project root:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

## First full-universe run

```bash
python -m nse_alpha.cli \
  --refresh-universe \
  --period 10y \
  --min-market-cap-cr 0 \
  --min-promoter-holding 0 \
  --min-history-years 5 \
  --min-avg-traded-value-cr 0.5 \
  --output-dir outputs/reports
```

The first universe enrichment can take a long time because it requests metadata for thousands of symbols. It uses four workers by default and stores results in `data/cache/yahoo_metadata.csv`. Later runs use the cache. If NSE or Yahoo blocks requests, retry later; do not interpret a partial metadata result as a complete scan.

For a faster smoke test using the bundled sample files (not five-year research):

```bash
python -m nse_alpha.cli \
  --universe data/sample/universe.csv \
  --prices-csv data/sample/prices.csv \
  --min-history-years 0 \
  --min-avg-traded-value-cr 0 \
  --min-score-coverage 0 \
  --output-dir outputs/sample-run
```

## Filters

- `--min-market-cap-cr 0`: no minimum market-cap filter. Increase to eliminate micro/small companies if desired.
- `--min-promoter-holding 0`: disabled by default because the Yahoo metadata adapter does not provide a trustworthy promoter-holding field. If you supply a dated `promoter_holding_pct` column and set a positive threshold, missing values are excluded and recorded.
- `--min-history-years 5`: require approximately five years of daily observations. Newly listed companies are therefore excluded from the primary ranking; they remain visible in the audit.
- `--min-avg-traded-value-cr 0.5`: 20-session average traded value floor in INR crore. Set to 0 to disable.
- `--min-score-coverage 70`: require at least 70% of configured feature weight to be observable.

## Optional official AMFI ranks

Prepare a CSV with columns `symbol,market_cap_rank` from the latest official AMFI categorisation file and run:

```bash
python -m nse_alpha.cli --amfi-ranks data/raw/amfi_market_cap_ranks.csv
```

Official AMFI categories use ranks 1–100 (large), 101–250 (mid), and 251 onward (small). Symbols missing from the supplied official list are marked `unclassified`; the code deliberately does not mix official ranks with an independently ranked subset. See the [AMFI categorisation page](https://www.amfiindia.com/otherdata/categorisation-of-stocks).

## Output files

`outputs/reports/` contains:

- `opportunity_ranking.csv` — all final ranked survivors.
- `large_cap_ranking.csv`, `mid_cap_ranking.csv`, `small_cap_ranking.csv` — independent segment rankings (files are written even when empty).
- `large_cap_top_20.csv`, `mid_cap_top_20.csv`, `small_cap_top_20.csv` — top K within each segment.
- `screening_audit.csv` — all post-master exclusions and survivors with stage/reason.
- `data/raw/nse_master_exclusions.csv` — NSE master rows excluded by series/name-based instrument rules.
- `fundamental_exclusions.csv`, `price_exclusions.csv`, `no_price_history.csv`, `score_coverage_exclusions.csv` — stage-specific audit ledgers.
- `market_breadth.csv`, `latest_report.md`.

Caches:
- `data/cache/yahoo_metadata.csv`
- `data/cache/prices_daily.csv`

## Quant research guardrails

- NSE's security master is a listing universe, not a guarantee that every instrument is a liquid ordinary share; exclusions and board coverage are recorded.
- Yahoo Finance is unofficial, can throttle, omit fields, revise history or fail. Validate critical fundamentals with exchange filings/company disclosures.
- Current market-cap estimates are not point-in-time AMFI ranks. Use official AMFI files for official large/mid/small labels.
- A five- or ten-year lookback does not remove survivorship bias. A serious backtest needs historical constituents, delisted securities, point-in-time fundamentals, corporate actions, costs, slippage, capacity and walk-forward/out-of-sample evaluation.
- Percentile weights are transparent research heuristics, not trained or validated alpha coefficients. Scores are relative ranks, not expected returns or probabilities.
- Do not treat a high score as a buy signal.
