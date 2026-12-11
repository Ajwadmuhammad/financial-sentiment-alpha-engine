# FINAL PROJECT COMPLETION REPORT

Generated 2026-12-01 10:57 UTC by `scripts/build_completion_report.py`. Statuses that depend on outcomes are computed from artifacts on disk.

## Summary

* **Tests:** 187 run, 0 failures, 0 errors, 0 skipped (368 s). **Line coverage: 71.5%** (SRS target 70%).
* **Gold v2:** 222,258 scored text units; complete = True; SHA-256 `4aca7997c5c44d5a…`.
* **Gold v2 independent audit** (`scripts/verify_gold_v2.py` → `docs/GOLD_V2_VERIFICATION.md`): 222,258 eligible units, 0 missing, 0 duplicates, FinBERT 217,838/217,838 scored, 0 failed; verdict complete = True.
* **Requirement status counts:** {'COMPLETE': 36, 'PARTIAL': 3, 'ALTERNATIVE': 3, 'BLOCKED': 2}.

## Requirement mapping

| ID | Requirement | Implemented functionality | Code / files | Test evidence | Status | Limitations |
|---|---|---|---|---|---|---|
| FR-01 | Collect 10-K, 10-Q, relevant 8-K with timestamps | Full submissions history (all pages, multi-CIK), all 10-K/10-Q/8-K 2019-2026, 8-K items -> relevance, documents + EX-99.1/EX-13, acceptance timestamps | `ingestion/sec_documents.py`, `scripts/run_sec_documents.py` | `tests/unit/test_stage_b.py` | COMPLETE | None for the 30-stock universe (one transient 504 retried successfully). |
| FR-02 | Ingest earnings-call transcripts with call date/time | Not ingested. Labelled proxy: 8-K Item 2.02 EX-99.1 earnings press releases (never counted as transcripts). Candidate sources evaluated in `docs/SOURCE_DECISION_LOG.md` | `ingestion/sec_documents.py`, `engineering/sec_silver.py` | `tests/unit/test_stage_b.py` | BLOCKED | No transcript source with confirmed licence terms; the best free corpus has Capital IQ provenance. Owner/supervisor licence decision required. |
| FR-03 | Financial-news headlines + timestamps | Yahoo RSS (live) + Finnhub company news (2025-12 onward, daily) + Ashraq archive + FNSPID All_external and NASDAQ files (CC BY-NC 4.0, checksum-verified, date-only); FR-08 validation; cross-source dedup preferring precise timestamps | `ingestion/financial_news.py`, `ingestion/finnhub_news.py`, `scripts/extract_fnspid.py`, `engineering/cleaner.py` | `tests/unit/test_phase4r_pipeline.py`, `tests/unit/test_stage_b.py`, `tests/unit/test_finnhub_news.py` | PARTIAL | No free news for 2024-01..2025-11 (all tickers); 11 tickers have no news 2021-2023 in FNSPID; Finnhub caps ~250 items/day (NVDA truncated on 81 days). |
| FR-04 | Posts/comments from finance communities | OAuth connector (posts; author not stored); coordinator reports 'unavailable' without credentials | `ingestion/reddit_discourse.py`, `ingestion/coordinator.py` | `tests/unit/test_ingestion.py`, `tests/unit/test_phase4r_pipeline.py` | BLOCKED | No Reddit API credentials yet: Reddit requires approval before an app can be created; a researcher access request was submitted 2026-11-28 and is pending. The official API has no 2019-2025 history. Comments not implemented. |
| FR-05 | Daily adjusted prices, benchmark, factor series | yfinance adj OHLCV for 30 stocks + SPY (1,984 sessions each); Fama-French 3F + momentum daily | `ingestion/market_prices.py`, `ingestion/factors.py` | `tests/unit/test_ingestion.py`, `tests/unit/test_stage_b.py`, `tests/unit/test_pit_precision.py` | COMPLETE | Delisted 2019 constituents have no free prices (survivorship disclosed); FF data ends 2026-09-30. |
| FR-06 | Cache raw responses, record failures, resume | Append-only Bronze snapshots; ledgered HTTP client (JSONL ledger, gzip cache, retry/backoff, failed_requests); resumable document, extraction and sentiment caches | `utils/http_client.py`, `utils/bronze_io.py` | `tests/unit/test_bronze_io_and_http.py` | COMPLETE |  |
| FR-07 | Remove markup/boilerplate/duplicates, keep raw | HTML->text (hidden XBRL, numeric tables, running headers removed); per-ticker and cross-source dedup; raw kept write-once + backups | `engineering/sec_text.py`, `engineering/cleaner.py` | `tests/unit/test_stage_b.py`, `tests/unit/test_phase4r_pipeline.py` | COMPLETE |  |
| FR-08 | Validated ticker linking; exclude ambiguous | Alias-based link validation: validated / ambiguous (roundups, multi-company) / unrelated; only validated feed signals; multi-ticker story flags | `engineering/relevance.py`, `config/universe_2019_top30.csv` | `tests/unit/test_stage_b.py` | COMPLETE | Conservative aliases miss some genuine headlines (e.g. bare 'Visa'). |
| FR-09 | Store source, ticker, UTC ts, id/hash, cleaned text | Silver news + SEC documents tables with all fields, raw SHA-256 and Bronze path | `engineering/cleaner.py`, `engineering/sec_silver.py` | `tests/unit/test_phase4r_pipeline.py` | COMPLETE |  |
| FR-10 | Chunk long docs; aggregate chunk scores | 510-token windows, token-weighted mean; systematic sample of <= 6 windows per document (CPU budget) | `sentiment/gold_v2.py` | `tests/unit/test_gold_v2_eval.py` | COMPLETE | Documents longer than 6 windows are scored on an evenly spaced sample (recorded per row). |
| FR-11 | FinBERT pos/neg/neu + net sentiment | Gold v2 finbert_* probabilities, finbert_net, label, model revision/precision provenance | `sentiment/gold_v2.py` | `tests/unit/test_gold_v2_eval.py`, `tests/unit/test_sentiment.py` | COMPLETE |  |
| FR-12 | LM tone + uncertainty benchmark | LM counts, % of words, tone (NaN without polarity words), uncertainty/litigious/constraining/complexity | `sentiment/gold_v2.py`, `sentiment/loughran_mcdonald.py` | `tests/unit/test_gold_v2_eval.py`, `tests/unit/test_sentiment.py` | COMPLETE |  |
| FR-13 | Optional embedding/LLM scorer | MiniLM embeddings + logistic regression, cross-validated on PhraseBank | `sentiment/evaluation.py` | `tests/unit/test_gold_v2_eval.py` | COMPLETE |  |
| FR-14 | Evaluate model on labelled sample | FinBERT / LM / embedding on PhraseBank AllAgree + 50Agree with training-overlap disclosure | `sentiment/evaluation.py` | `tests/unit/test_gold_v2_eval.py` | COMPLETE |  |
| FR-15 | Map events to first eligible trading period | 09:30 ET rule, date-only -> next session, NYSE calendar, z-scores from strictly earlier events, entry at close of actionable day | `engineering/pit_aligner.py`, `signals/events.py`, `backtesting/engine.py` | `tests/unit/test_silver_engineering.py`, `tests/unit/test_pit_precision.py`, `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| FR-16 | Abnormal returns (market / factor model), 1/3/5/10d | Market-model and FF4 CARs, tradable + reaction windows, estimation [-250,-11] | `signals/returns.py` | `tests/unit/test_signals_backtest.py` | COMPLETE | No intraday prices: tradable window starts at the close of the actionable day. |
| FR-17 | Rank IC, quantile returns, regressions with uncertainty | Daily Spearman IC (Newey-West), tercile spreads, event regressions (date-clustered SEs) | `signals/analysis.py` | `tests/unit/test_analysis_repro.py` | COMPLETE | 30-stock cross-section is small. |
| FR-18 | Sources separately and combined; incremental contribution | Per-source event studies and panels; news-vs-SEC joint regressions | `signals/analysis.py`, `signals/events.py` | `tests/unit/test_analysis_repro.py` | PARTIAL | Transcripts and Reddit cannot be evaluated (no data); news overlaps SEC in 2019-2023 (uneven by ticker) and from 2025-12; no news in 2024-01..2025-11. |
| FR-19 | Long top / short bottom portfolio | Dollar-neutral tercile long/short | `backtesting/engine.py` | `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| FR-20 | Configurable holding, rebalancing, construction | holding_days, quantile, gross exposure, min names (config) | `backtesting/engine.py`, `config/default.yaml` | `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| FR-21 | Commissions, slippage, borrow costs | Turnover-based commission + slippage; daily borrow on shorts; cost sensitivity | `backtesting/engine.py`, `backtesting/pipeline.py` | `tests/unit/test_signals_backtest.py` | COMPLETE | No market-impact model. |
| FR-22 | Ann. return, Sharpe, MDD, turnover, hit rate, gross and net | performance(), gross and net per split, vs SPY; FF4 alpha | `backtesting/engine.py` | `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| FR-23 | Out-of-sample / walk-forward with pre-defined splits | Pre-registered IS 2019-22 / OOS 2023-25 / 2026 holdout; expanding yearly walk-forward | `config/default.yaml`, `backtesting/engine.py` | `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| FR-24 | Report: coverage, sentiment, event study, backtest | Generated report + figures from pipeline outputs; coverage report | `reporting/report.py`, `scripts/audit_coverage.py` | `tests/unit/test_analysis_repro.py` | COMPLETE |  |
| FR-25 | Reproduce from raw data + config + seed via one command | `scripts/run_pipeline.py`; seeds; deterministic stages; run manifest with checksums | `scripts/run_pipeline.py`, `reporting/report.py` | `tests/unit/test_analysis_repro.py`, `tests/unit/test_phase4r_pipeline.py` | COMPLETE | Ingestion from live sources is not bit-reproducible (vendors revise data); everything downstream of stored Bronze is. |
| NFR-01 | ~500 MB text in 4 h (target) | Measured: FinBERT fp32 ~1.4-1.8 s per 510-token window; INT8 rejected; LM on all text, FinBERT on sampled windows | `scripts/benchmark_finbert.py` | - | ALTERNATIVE | Target not achievable for FinBERT on an i3-6006U (below the 16 GB reference); documented. |
| NFR-02 | Common queries <= 10 s | DuckDB/Parquet; large text in separate tables | `scripts/audit_*.py` | - | COMPLETE | Not formally benchmarked beyond the pipeline's own query times. |
| NFR-03 | Credentials outside code | `.env` loader; SEC_USER_AGENT and Reddit keys only from env | `config/settings.py` | `tests/unit/test_phase4r_pipeline.py` | COMPLETE |  |
| NFR-04 | Minimise social-media personal data | Reddit connector stores no author identifiers | `ingestion/reddit_discourse.py` | - | COMPLETE | No Reddit data collected. |
| NFR-05 | No brokerage / live orders | None present | - | - | COMPLETE |  |
| QA-Reproducibility | Same inputs/config/seed -> same outputs | Deterministic Silver/Gold/signals/backtest; checksums; manifest | `reporting/report.py` | `tests/unit/test_analysis_repro.py` | COMPLETE |  |
| QA-Auditability | Tests verify no use of unavailable observations | PIT, date-only, z-score, CAR window and backtest timing tests | - | `tests/unit/test_pit_precision.py`, `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| QA-Modularity | Replaceable connectors/models/backtester | Separate modules per connector, scorer, engine; VectorBT cross-check uses the same weights | `src/alpha_engine/*` | - | COMPLETE | No formal abstract base classes. |
| QA-Testability | Automated tests; 70% coverage target | 187 tests; coverage 71.5% | `tests/unit/*` | all | COMPLETE |  |
| QA-Portability | Windows/Linux/macOS | No hard-coded drive paths in code; paths from config/env | `config/settings.py` | `tests/unit/test_phase4r_pipeline.py` | PARTIAL | Only exercised on Windows; config default data_root is a Windows path (override via DATA_ROOT). |
| Backtest library (SRS 3.3) | Backtrader or VectorBT | pandas engine primary; VectorBT cross-check in an isolated conda env | `backtesting/engine.py`, `scripts/vectorbt_crosscheck.py` | - | ALTERNATIVE | VectorBT cannot run in the main env (numba vs NumPy 2.4). |
| Universe (SRS 2.6) | S&P 500 working universe, membership fixed | 30-stock rule-based subset of 2019-01-01 membership (decision U-1) | `scripts/build_universe.py`, `docs/UNIVERSE_SELECTION.md` | - | ALTERNATIVE | Subset, not the full S&P 500; delisted constituents unavailable; TSLA not a 2019 member. |
| Notebooks (SRS 3.1) | Exploratory notebooks | `notebooks/01_explore_gold_v2.ipynb` (executed) | `notebooks/` | - | COMPLETE |  |
| AC-1 | Run ingests sources or reports unavailable with reasons | Coordinator source_status for every source | `ingestion/coordinator.py` | `tests/unit/test_phase4r_pipeline.py` | COMPLETE |  |
| AC-2 | Every event has source, security id, PIT timestamp | Gold v2 / events carry ticker, source, published_at_utc, actionable date, precision | `sentiment/gold_v2.py` | `tests/unit/test_pit_precision.py` | COMPLETE |  |
| AC-3 | Scores traceable to document and model | unit_id/document_ref/raw SHA-256 + model revision, precision, dictionary SHA-256 | `sentiment/gold_v2.py` | `tests/unit/test_gold_v2_eval.py` | COMPLETE |  |
| AC-4 | Results reproducible from config + stored data | run_pipeline + manifest | `scripts/run_pipeline.py` | `tests/unit/test_analysis_repro.py` | COMPLETE |  |
| AC-5 | Gross and net results + out-of-sample | backtest_summary (gross/net by split), walk-forward | `backtesting/pipeline.py` | `tests/unit/test_signals_backtest.py` | COMPLETE |  |
| AC-6 | Document coverage gaps, assumptions, limitations | Coverage report, source decision log, report limitations | `docs/DATA_COVERAGE.md`, `docs/SOURCE_DECISION_LOG.md` | - | COMPLETE |  |

## Requirements that remain blocked or partially implemented

* **FR-02** (BLOCKED): No transcript source with confirmed licence terms; the best free corpus has Capital IQ provenance. Owner/supervisor licence decision required.
* **FR-03** (PARTIAL): No free news for 2024-01..2025-11 (all tickers); 11 tickers have no news 2021-2023 in FNSPID; Finnhub caps ~250 items/day (NVDA truncated on 81 days).
* **FR-04** (BLOCKED): No Reddit API credentials yet: Reddit requires approval before an app can be created; a researcher access request was submitted 2026-11-28 and is pending. The official API has no 2019-2025 history. Comments not implemented.
* **FR-18** (PARTIAL): Transcripts and Reddit cannot be evaluated (no data); news overlaps SEC in 2019-2023 (uneven by ticker) and from 2025-12; no news in 2024-01..2025-11.
* **NFR-01** (ALTERNATIVE): Target not achievable for FinBERT on an i3-6006U (below the 16 GB reference); documented.
* **QA-Portability** (PARTIAL): Only exercised on Windows; config default data_root is a Windows path (override via DATA_ROOT).
* **Backtest library (SRS 3.3)** (ALTERNATIVE): VectorBT cannot run in the main env (numba vs NumPy 2.4).
* **Universe (SRS 2.6)** (ALTERNATIVE): Subset, not the full S&P 500; delisted constituents unavailable; TSLA not a 2019 member.

## Deliverables

| Deliverable | Location |
|---|---|
| Source code | `src/alpha_engine/` (ingestion, engineering, sentiment, signals, backtesting, reporting) |
| Directory structure / technical docs | `docs/TECHNICAL_DOCUMENTATION.md`, `README.md` |
| Requirements reconciliation | `docs/REQUIREMENTS_RECONCILIATION.md` (updated) |
| Installation + one-command pipeline | `docs/TECHNICAL_DOCUMENTATION.md` §1–2, `scripts/run_pipeline.py` |
| Data coverage report | `docs/DATA_COVERAGE.md`, `docs/UNIVERSE_SELECTION.md`, `docs/SOURCE_DECISION_LOG.md` |
| Final Gold dataset | `D:\FinancialSentimentData\gold\sentiment\gold_sentiment_v2.parquet` (+ .sha256, manifest); Gold v1 preserved |
| Signal outputs | `D:\FinancialSentimentData\gold\signals\` + `reports/tables/event_study.csv`, `panel_ic*.csv`, `panel_terciles.csv`, `incremental.csv` |
| Backtesting results | `D:\FinancialSentimentData\gold\backtest\` + `reports/tables/backtest_summary.csv`, `cost_sensitivity.csv`, `walk_forward_choices.csv` |
| Final research report | `reports/FINAL_RESEARCH_REPORT.md` (+ `reports/figures/`, `reports/run_manifest.json`) |
| Test results + coverage | `reports/tests/junit.xml`, `reports/tests/coverage.json` |
| Gold v2 completeness audit | `docs/GOLD_V2_VERIFICATION.md`, `reports/tables/gold_v2_verification.json` |
| Research dashboard (read-only) | `dashboard/app.py`, `docs/DASHBOARD.md` |
| Exploratory notebook (executed on final Gold v2) | `notebooks/01_explore_gold_v2.ipynb` |
| VectorBT cross-check | `reports/tables/vectorbt_crosscheck.json` |
