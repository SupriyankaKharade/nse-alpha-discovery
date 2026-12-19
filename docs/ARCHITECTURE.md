# Architecture — V0.3

```text
NSE EQ + SME security masters
            |
            v
Full symbol universe + metadata cache (market cap / sector)
            |
            +----> NSE master instrument exclusions ledger
            |
            v
Classification on full universe (AMFI ranks if provided; else estimated cap ranks)
            |
            v
Fundamental eligibility screen -----------------> fundamental_exclusions.csv
            |
            v
10y daily adjusted prices + local cache
            |
            v
History + liquidity screen ----------------------> price_exclusions.csv
            |
            v
Multi-horizon metrics + coverage gate -----------> score_coverage_exclusions.csv
            |
            v
Sector/size percentile scoring + independent segment ranks
            |
            v
CSV reports + market breadth + screening audit
```

## Data contracts

- NSE master supplies symbol, company name, listing board and (where available) ISIN.
- Yahoo metadata supplies current market cap and sector only. Insider ownership is never substituted for promoter holding.
- Optional official AMFI CSV contract: `symbol,market_cap_rank`.
- Price rows: `date,symbol,open,high,low,close,volume` with auto-adjusted OHLC from Yahoo.

## Failure policy

Provider errors are logged and missing metadata/prices are screened out with explicit audit reasons. Do not silently fill unknown fundamentals or price history with zeros. Metadata and price caches reduce repeated calls but must be refreshed and validated for production research.
