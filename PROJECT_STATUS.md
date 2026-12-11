# Project Status & Milestone Tracker

**Project:** Multi-Source Financial Sentiment & Alt-Data Alpha Engine
**Current phase:** Phases 4R–7 delivered on the final Gold v2. Two requirements are blocked and three are partial (see below).
**Last updated:** 2026-12-01
**Authoritative documents:** `FINAL_PROJECT_COMPLETION_REPORT.md` (requirement-by-requirement status) · `reports/FINAL_RESEARCH_REPORT.md` (results) · `docs/GOLD_V2_VERIFICATION.md` · `docs/DATA_COVERAGE.md` · `docs/SOURCE_DECISION_LOG.md`

> Earlier versions of this file reported Phase 3 complete with a 16:00 ET cutoff and "19/19 tests". The 2026-11-26 audit superseded them. The implemented cutoff is 09:30 ET.

## Phase status (verified)

| Phase | Status | Notes |
|---|---|---|
| 0–1 Architecture, foundation | Complete | CPU-only; DuckDB + Parquet; config/env driven |
| 2 Ingestion | Partially complete | Prices, Fama-French and SEC (2019–2026, 30 stocks) complete. News partial: 2019–2023 from the archives and the FNSPID NASDAQ file (checksum-verified; 11 tickers have nothing after 2020), and 2025-12-03 onward from Finnhub (311,106 items) plus Yahoo RSS, both updated daily. **No free news exists for 2024-01..2025-11.** **Reddit blocked** (HTTP 403 when creating an API app). **Transcripts blocked** (licence); a labelled 8-K Item 2.02 press-release proxy is used instead. |
| 3 Data engineering | Complete | PIT 09:30 ET rule; date-only stamps go to the next session; multi-version Bronze; SEC sections; FR-08 link validation |
| 4 Sentiment (Gold v2) | Complete | 222,258 / 222,258 eligible units incl. 88,299 Finnhub summaries (grows daily); 217,838 FinBERT scores with 0 failures; independent audit passed. Gold v1 preserved. Extractor 1.5 adds WFC's MD&A and Risk Factors from its annual-report exhibit. |
| 5 Signals | Complete | Event study, IC (Newey-West), terciles, incremental news-vs-SEC |
| 6 Backtesting | Complete | Pandas engine; VectorBT cross-check (corr 1.0, max daily diff 1.3e-8, 2026-12-01); costs, borrow, walk-forward |
| 7 Reporting | Complete | Final report, figures, run manifest, executed notebook, read-only dashboard |
| Monitoring (added 2026-11-28) | Running | `scripts/daily_update.py`, scheduled daily (Tue–Sat 04:30) as "AlphaEngine Daily Update"; prices, SEC, Yahoo RSS and Finnhub news. See `docs/MONITORING.md` |

## Headline result (honest summary)

Primary strategy (`combined`, 5-day rebalance, long the top third and short the bottom third, after costs), as of 2026-12-01: net Sharpe **−0.82 in-sample, +0.12 out-of-sample and +0.85 in the 2026 holdout**. FF4 alpha is not significant in any split (t = −1.65, +0.52, +0.97), so there is no statistically reliable alpha. **Correction 2026-12-01 (disclosed):** earlier runs held 9 names per side instead of the declared third (10 of 30), because 30 × 0.3333333333 was rounded down. The rounding was fixed to match the declared rule (test `test_third_of_30_names_is_10_per_side_with_config_quantile`); it was found while documenting the system, after the earlier results had been seen. Pre-fix results (Sharpe −0.82 / +0.22 / +0.33; t = −1.66 / +0.75 / +0.34) are kept in `reports/tables/backtest_summary_prefix_9names_20261201.csv`. Re-running the old rule on the current data reproduces the pre-fix numbers exactly, so the change comes from the fix alone, not from new data. Exploratory Finnhub summaries (88,299 scored) add no predictive power over headlines (report section 4b). Full details are in `reports/FINAL_RESEARCH_REPORT.md`.

## Tests

187 tests pass (2026-12-01). Line coverage is 71.5% (target 70%). Results are in `reports/tests/`.

## Open owner decisions

1. Transcript licence: (a) leave blocked; (b) obtain a licensed source; (c) supervisor-approved academic use.
2. Reddit: Data API access request submitted 2026-11-28 (researcher route, college email). Waiting for approval; then create a "script" app and add the credentials to `.env`.
3. (Done 2026-11-28) FNSPID NASDAQ file downloaded, checksum-verified and extracted (132,391 rows, 2019–2023).
4. Temporary download files (`cache/downloads`, ~29 GB): owner chose on 2026-11-28 to keep them.
5. (Done 2026-11-28) personal email removed from `.env.example`.
6. (Done 2026-11-28) Finnhub key added; one-year backfill loaded and the daily update now includes Finnhub.
