# NSE Alpha Discovery Engine

A free-first, Python-based NSE equity research toolkit that applies practical DSA patterns to a filtered stock universe. It is designed for VS Code development, GitHub version control, automated tests, and optional scheduled GitHub Actions runs.

> **Important:** This is a research and learning project, not investment advice or an automated trading system. The bundled CSVs contain illustrative sample values only. They are not verified current NSE facts and must never be used to make investment decisions.

## What it currently does

- Loads a company universe CSV and filters on **market cap > ₹5,000 crore** and **promoter holding > 40%** (strictly greater than, not greater-than-or-equal).
- Loads local OHLCV CSV data or fetches historical prices using `yfinance` (`SYMBOL.NS`). Yahoo Finance access is unofficial, best-effort, may be delayed/throttled/incomplete, and is not an official NSE data feed.
- Defaults to fetching 5 years of daily history (`--period 5y`); local CSV mode uses only the dates actually present in that file.
- Calculates 20/60/252-session returns where enough history exists, volume ratio, prior 50-session high breakout flag, annualised volatility, observed maximum drawdown, positive-day ratio and a 20-session LIS feature.
- Classifies companies using official `market_cap_rank` when supplied: ranks 1–100 large cap, 101–250 mid cap, 251+ small cap. If absent, rank is derived from the supplied CSV market caps; this is only valid if that CSV is a complete market universe.
- Produces independent rankings for each market-cap segment.
- Normalizes features as percentiles within sector + size segment (minimum 5 peers), falling back to size segment and then the eligible universe.
- Uses a transparent weighted percentile score; missing features are omitted and remaining weights renormalized. `score_coverage_pct` exposes how much of the intended weight was available.
- Uses a two-heap `MedianFinder` to calculate the cross-sectional median daily return by date.
- Writes CSV rankings, market breadth and a Markdown research snapshot.
- Includes unit/integration tests and GitHub Actions CI.

## 1. Requirements

- Python 3.10 or newer (Python 3.11 recommended)
- Git
- VS Code (recommended)
- Internet access only for fetching prices/installing dependencies; sample mode runs from local CSVs.

All dependencies are free/open-source. No API key is required. GitHub Actions has free-tier limits; scheduled jobs are optional and depend on your account's available minutes.

## 2. Open in VS Code

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/nse-alpha-discovery.git
cd nse-alpha-discovery
code .
```

Create a virtual environment:

**macOS/Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

**Windows PowerShell**
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

## 3. First run (offline sample data)

This verifies that the application works without calling any market-data service:

```bash
python -m nse_alpha.cli --universe data/sample/universe.csv --prices-csv data/sample/prices.csv --output-dir outputs/reports
```

Or after installation:

```bash
nse-alpha --universe data/sample/universe.csv --prices-csv data/sample/prices.csv
```

Expected outputs:

- `outputs/reports/opportunity_ranking.csv`
- `outputs/reports/market_breadth.csv`
- `outputs/reports/latest_report.md`
- `outputs/reports/large_cap_ranking.csv`, `mid_cap_ranking.csv`, `small_cap_ranking.csv` (when the segment has companies)

The sample data is deliberately tiny and illustrative. It tests the plumbing, not investment hypotheses.

## 4. Configure a real stock universe

Copy `data/raw/universe_template.csv` to `data/raw/universe.csv`, then populate it with verified values. Create `data/raw/universe.csv` with these required columns:

| Column | Meaning | Example |
|---|---|---|
| `symbol` | NSE trading symbol without `.NS` | `RELIANCE` |
| `company_name` | Company name | `Reliance Industries Ltd` |
| `sector` | Sector classification | `Energy` |
| `market_cap_cr` | Market capitalisation in ₹ crore | `1900000` |
| `promoter_holding_pct` | Latest disclosed promoter + promoter group holding (%) | `50.1` |

Recommended audit columns: `shareholding_as_of`, `market_cap_as_of`, `source`, `source_url`, `retrieved_at`. The loader preserves extra columns. For reliable large/mid/small classifications, populate `market_cap_rank` from the official AMFI list for the relevant period. If omitted, ranks are derived from the rows in your CSV; do not use a filtered or partial CSV to derive official-style size buckets. Refresh the shareholding value from the latest official quarterly shareholding pattern and record its reporting date. Market cap must have a clearly recorded as-of date. Do not assume that promoter holding is available daily.

**Data governance:** NSE filings and exchange data are the authoritative reference for disclosures. Review NSE data terms before bulk downloading or redistributing. Free third-party sources may have different definitions, delays, coverage and usage terms. Never fill missing promoter holdings with zero or infer market cap from an unverified source.

## 5. Run with best-effort free historical prices

Once `data/raw/universe.csv` is populated:

```bash
nse-alpha --universe data/raw/universe.csv --period 5y --output-dir outputs/reports
```

The app requests each ticker as `SYMBOL.NS` from Yahoo Finance. Some symbols may fail, be renamed, have insufficient history or be unavailable. Check the console warnings and compare a sample against an authoritative source. For reproducible runs, save the provider output as a local CSV and rerun with `--prices-csv`.

Price CSV required columns: `date,symbol,close,volume`. Optional: `open,high,low`. Dates should be ISO formatted and prices should be consistently adjusted or unadjusted. The provider currently uses adjusted prices. Do not mix adjusted and unadjusted series in one analysis.

## 6. Run tests and quality checks

```bash
pytest
pytest --cov=nse_alpha --cov-report=term-missing
ruff check src tests
```

VS Code can run pytest from the Testing panel. GitHub Actions runs tests and Ruff on pushes and pull requests to `main` and `develop`.

## 7. Git and GitHub workflow

Create an empty GitHub repository named `nse-alpha-discovery`, then:

```bash
git init
git add .
git commit -m "feat: scaffold NSE alpha discovery engine"
git branch -M main
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/nse-alpha-discovery.git
git push -u origin main
```

Suggested branch model:

- `main`: stable, tested version.
- `develop`: integration branch.
- `feature/<name>`: one scanner or algorithm per branch.
- Pull requests: tests + Ruff must pass before merge.

Example:
```bash
git checkout -b feature/sector-relative-strength
# implement + add tests
git add src tests
git commit -m "feat: add sector relative strength scanner"
git push -u origin feature/sector-relative-strength
```

## 8. Optional daily GitHub Actions scan

The workflow `.github/workflows/daily-scan.yml` is a manual/scheduled starter. Before enabling it:

1. Add a verified `data/raw/universe.csv` to the repository (or adapt the workflow to download a lawful, stable source).
2. Change the workflow's universe argument from the sample CSV to `data/raw/universe.csv`.
3. Review the data provider's terms and GitHub Actions free-tier limits.
4. Enable Actions write permission if you want the workflow to commit generated reports.

The scheduled workflow is not a guaranteed market-data service. Provider outages, throttling, symbol changes and GitHub schedule delays can occur. For that reason, it must not be treated as a trading alert system.

## 9. Current algorithm inventory

| Algorithm | Module | Stock-research use |
|---|---|---|
| Two heaps / streaming median | `algorithms/heaps.py` | Daily cross-sectional median return |
| Heap Top-K | `algorithms/heaps.py` | Rank leading candidates |
| Monotonic deque | `algorithms/windows.py` | Rolling highs/lows |
| LIS, O(n log n) | `algorithms/dynamic.py` | Trend-shape feature on price series |
| Kadane | `algorithms/dynamic.py` | Maximum contiguous return-sum primitive |
| Sliding windows / pct change | `analytics/metrics.py` | 20/60/252-session returns and volume |

The remaining roadmap (segment trees, graph analysis, filings NLP, portfolio optimisation, walk-forward backtesting and AI research agents) is intentionally not represented as completed functionality. Add each as a separately tested module rather than presenting a placeholder as a working feature.

## 10. Known limitations and next engineering milestones

1. **Universe refresh:** currently CSV-driven; build a versioned, source-attributed updater only after validating a permitted source.
2. **Promoter data:** quarterly/periodic disclosures, not a live field. Track reporting period and ingestion timestamp.
3. **Market cap:** must be timestamped and consistently defined; current project expects it as an input.
4. **Price provider:** yfinance is unofficial and can fail. Add a provider interface and local cache before scaling to the full NSE universe.
5. **Scoring:** heuristic ranking is explainable but unvalidated. It is not a probability or expected return.
6. **Backtesting:** no production backtester yet. Add point-in-time universe membership, delisted stocks, transaction costs, slippage, liquidity constraints and walk-forward validation before evaluating strategies.
7. **AI:** no paid LLM dependency is included. AI summaries can be added later using a locally run model or optional free-tier service, but all numerical calculations should remain deterministic Python.

## License

MIT for this project code. This license does not grant rights to third-party market data or exchange datasets; their terms continue to apply.

### Percentile score weights (V0.2)

| Feature | Weight | Preferred direction |
|---|---:|---|
| 20-session return | 10% | Higher |
| 60-session return | 15% | Higher |
| 252-session return | 20% | Higher |
| Volume ratio | 10% | Higher (interpret with context) |
| Positive-day ratio | 10% | Higher |
| Annualised volatility | 15% | Lower |
| Observed maximum drawdown | 10% | Less severe / closer to zero |
| 20-session LIS length | 10% | Higher |

Weights are transparent initial heuristics, not statistically fitted. Missing features are excluded for a company and the remaining weights are renormalised. Review `score_coverage_pct` before comparing scores with materially different data coverage.
