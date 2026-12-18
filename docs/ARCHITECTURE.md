# Architecture and engineering contracts

## Data flow

`Universe CSV -> strict filter -> price adapter -> per-symbol metrics -> cross-sectional median -> transparent score -> CSV/Markdown outputs`

## Core contracts

- Symbols are stored without the `.NS` provider suffix.
- Market capitalisation is denominated in INR crore.
- Promoter holding is a percentage from 0 to 100.
- Returns are decimal fractions internally (0.05 = 5%).
- Each stock's time series is sorted chronologically and duplicate dates are collapsed to the last record.
- Cross-sectional medians are calculated separately for each date across symbols with a valid daily return.
- A missing return remains missing; it is not converted to zero.
- The universe is point-in-time only to the extent the supplied CSV is point-in-time. Historical backtests must not use today's constituents/ownership values for past dates.

## Failure handling

- A malformed universe or price CSV fails fast with a useful validation error.
- Provider errors are isolated per ticker; an entirely empty fetch fails the run.
- A run with no qualifying companies exits without producing fabricated observations.
- Reports label the output as research, not investment advice.

## Algorithm complexity

- Streaming median insertion: O(log n); median lookup: O(1).
- Top-K using heap selection: O(n log k) expected implementation complexity.
- Rolling max/min: O(n) per series using monotonic deque.
- LIS: O(n log n).
- Kadane: O(n).

## Security and operations

No secrets or API keys are required. Do not commit broker credentials, personal tokens or private data. Treat downloaded announcements and financial documents as untrusted input. Keep source URL, reporting date and retrieval timestamp with each fundamental dataset.
