# Multi-Source Financial Sentiment & Alt-Data Alpha Engine

An academic research pipeline (SRS v1.0) that collects timestamped financial text (SEC filings, earnings press releases, financial news) and market data for a 30-stock universe. It scores the text with FinBERT and the Loughran–McDonald dictionary, builds point-in-time sentiment signals, measures abnormal returns over 1/3/5/10 trading days, and evaluates a cost-aware long/short strategy with in-sample, out-of-sample and walk-forward tests. It is a **historical research tool**: no live trading, no brokerage, no investment advice.

| Start here | |
|---|---|
| Results | `reports/FINAL_RESEARCH_REPORT.md` |
| Requirement-by-requirement status | `FINAL_PROJECT_COMPLETION_REPORT.md` |
| Architecture, data contracts, installation | `docs/TECHNICAL_DOCUMENTATION.md` |
| Data coverage and gaps | `docs/DATA_COVERAGE.md`, `docs/SOURCE_DECISION_LOG.md`, `docs/UNIVERSE_SELECTION.md` |
| History of the remediation work | `docs/CLAUDE_HANDOVER_AUDIT.md`, `docs/REQUIREMENTS_RECONCILIATION.md`, `docs/PHASE4R_PROGRESS.md` |

## Quick start

The verified interpreter is Anaconda Python 3.13 (`C:\Users\PC\anaconda3\python.exe`); exact versions are in `requirements-lock.txt`. Put `SEC_USER_AGENT` (and optional Reddit keys) in `.env`; see `.env.example`.

Reproduce every output from the stored raw data (no network):
```powershell
& C:\Users\PC\anaconda3\python.exe scripts\run_pipeline.py --stages silver gold evaluate signals backtest report
```
Refresh raw data first (append-only Bronze snapshots; nothing is overwritten):
```powershell
& C:\Users\PC\anaconda3\python.exe scripts\run_pipeline.py --stages ingest silver gold evaluate signals backtest report
```
Daily update (new prices, filings, headlines, sentiment and signals since the last run; see `docs/MONITORING.md`). A Windows scheduled task runs it each weekday morning after the US close:
```powershell
& C:\Users\PC\anaconda3\python.exe scripts\daily_update.py
```
Research dashboard (read-only, localhost only; see `docs/DASHBOARD.md`):
```powershell
& C:\Users\PC\anaconda3\python.exe -m streamlit run dashboard\app.py
```
Tests with coverage:
```powershell
& C:\Users\PC\anaconda3\python.exe -m pytest tests --cov=alpha_engine
```

## Layout

```
D:\FinancialSentimentProject\
├── config\default.yaml, universe_2019_top30.csv   pre-registered design, 30-stock universe
├── src\alpha_engine\
│   ├── ingestion\     SEC (index + documents), prices, news (RSS, archive, FNSPID), factors, Reddit
│   ├── engineering\   PIT alignment, cleaning/dedup, SEC HTML→text + sections, relevance (FR-08)
│   ├── sentiment\     FinBERT + Loughran–McDonald (Gold v1 legacy, Gold v2), PhraseBank evaluation
│   ├── signals\       events, abnormal returns, daily panel, event study / IC analysis
│   ├── backtesting\   pandas long/short engine, costs, metrics, walk-forward
│   ├── reporting\     report + figures + run manifest
│   └── utils\         append-only Bronze I/O, ledgered HTTP client, logging
├── scripts\           run_pipeline.py and stage / audit / benchmark utilities
├── tests\unit\        unit + data-invariant tests
├── dashboard\         Streamlit research dashboard (read-only, 7 pages)
├── notebooks\         exploratory notebook (reads Gold outputs)
├── reports\           final report, figures, tables, benchmarks, test results
└── docs\              technical documentation, audits, coverage, decision logs

D:\FinancialSentimentData\   bronze (append-only) · silver · gold (v1 preserved, v2) · cache · backups · logs
```
