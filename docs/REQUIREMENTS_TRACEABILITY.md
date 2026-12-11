# Requirements Traceability Matrix

| Req ID | Requirement Description | Architecture Component / Module | Implementation Phase | Status |
| :--- | :--- | :--- | :--- | :--- |
| **REQ-01** | Multi-source data ingestion (SEC EDGAR, Earnings Calls, News, Reddit, Prices) | `src.alpha_engine.ingestion` | Phase 2 | **PASSED** (17,856 prices, 206 SEC filings, 234 news records) |
| **REQ-02** | Text cleaning and deduplication | `src.alpha_engine.engineering.cleaner` | Phase 3 | **PASSED** (Whitespace normalization, cross-source deduplication) |
| **REQ-03** | Company and ticker identification / CIK mapping | `src.alpha_engine.engineering.entity_mapper` | Phase 3 | **PASSED** (100% resolution across 8 equities + SPY) |
| **REQ-04** | Timestamp preservation and Point-in-Time (PIT) alignment | `src.alpha_engine.engineering.pit_aligner` | Phase 3 | **PASSED** (Market 16:00 EST cutoff + trading calendar alignment) |
| **REQ-05** | FinBERT sentiment classification (CPU batched, cached) | `src.alpha_engine.sentiment.finbert_model` | Phase 4 | Scheduled |
| **REQ-06** | Loughran-McDonald financial dictionary baseline | `src.alpha_engine.sentiment.loughran_mcdonald` | Phase 4 | Scheduled |
| **REQ-07** | Sentiment signal construction (momentum, deltas, volume-weighting) | `src.alpha_engine.signals.signal_builder` | Phase 5 | Scheduled |
| **REQ-08** | Abnormal return analysis over 1, 3, 5, 10 trading days | `src.alpha_engine.signals.abnormal_returns` | Phase 5 | Scheduled |
| **REQ-09** | Information coefficient (IC / Rank IC) and quantile portfolio analysis | `src.alpha_engine.signals.ic_analyzer` | Phase 5 | Scheduled |
| **REQ-10** | Long/short historical backtesting using VectorBT | `src.alpha_engine.backtesting.engine` | Phase 6 | Scheduled |
| **REQ-11** | Transaction-cost adjustment (slippage, commissions, borrow fees) | `src.alpha_engine.backtesting.friction` | Phase 6 | Scheduled |
| **REQ-12** | Out-of-sample evaluation & walk-forward validation | `src.alpha_engine.backtesting.validator` | Phase 7 | Scheduled |
| **REQ-13** | Automated research reporting (tearsheets, risk analytics) | `src.alpha_engine.reporting.report_generator` | Phase 7 | Scheduled |
| **NFR-01** | Pure CPU Execution; no CUDA / GPU requirement | `src.alpha_engine.config.settings` | Phase 0 & 1 | **PASSED** |
| **NFR-02** | Bounded CPU concurrency (max 2 workers) & low-memory footprint | `src.alpha_engine.config.settings` | Phase 0 & 1 | **PASSED** |
| **NFR-03** | DuckDB + Parquet Medallion Lakehouse Foundation | `D:\FinancialSentimentData` | Phase 0-3 | **PASSED** |
| **NFR-04** | Dedicated D: Drive Source Code and Data Separation | `D:\FinancialSentimentProject`, `D:\FinancialSentimentData` | Phase 0-3 | **PASSED** |
| **NFR-05** | 8-company development basket isolated from research universe | `config/default.yaml` | Phase 0-3 | **PASSED** |
| **NFR-06** | Zero-Budget compliance (no paid APIs, authentic public data) | `src.alpha_engine.ingestion` | Phase 2 | **PASSED** |
| **NFR-07** | Bronze immutability & SHA-256 content preservation | `src.alpha_engine.engineering` | Phase 3 | **PASSED** |
| **NFR-08** | Date separation: Historical 2019-2025 vs Extended 2026 | `src.alpha_engine.engineering` | Phase 3 | **PASSED** |
