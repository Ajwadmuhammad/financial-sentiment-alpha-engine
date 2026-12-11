# Technical Documentation

Multi-Source Financial Sentiment & Alpha Engine: architecture, modules, data contracts and operation.
For results see `reports/FINAL_RESEARCH_REPORT.md`; for requirement status see `FINAL_PROJECT_COMPLETION_REPORT.md`.

## 1. Installation and environment

| Item | Value |
|---|---|
| Interpreter | Anaconda Python 3.13 (`C:\Users\PC\anaconda3\python.exe`). The system `python` on PATH lacks the packages. |
| Exact versions | `requirements-lock.txt` (verified 2026-11-26/27) |
| Minimal install | `pip install -r requirements.txt` then `pip install -e .` (editable install of `src/alpha_engine`) |
| Hardware | CPU only (torch `+cpu`), ≤ 2 worker threads/processes, 12 GB RAM, HDD |
| Credentials | `.env` in the project root (template: `.env.example`): `SEC_USER_AGENT` (required for SEC), optional `REDDIT_CLIENT_ID/SECRET/USER_AGENT`. Never commit or share `.env`. |
| Data root | `D:\FinancialSentimentData` (from `config/default.yaml`; override with `DATA_ROOT`) |
| Optional | `sentence-transformers` + `scikit-learn` for the FR-13 embedding scorer (already in Anaconda base). VectorBT is **not** installed in the main environment (see §7). |

```powershell
& C:\Users\PC\anaconda3\python.exe -m pip install -r requirements.txt
```
```powershell
& C:\Users\PC\anaconda3\python.exe -m pip install -e .
```

## 2. One-command pipeline (FR-25)

```powershell
& C:\Users\PC\anaconda3\python.exe scripts\run_pipeline.py --stages silver gold evaluate signals backtest report
```

Add `ingest` to refresh raw data from the network (append-only). Stages:

| Stage | Module | Output |
|---|---|---|
| ingest | `ingestion.coordinator` (+ `sec_documents`, `financial_news`, `market_prices`, `factors`, `reddit_discourse`) | Bronze snapshots `<TICKER>_<kind>.<UTC stamp>.<ext>`, SEC documents, request ledger |
| silver | `engineering.cleaner`, `engineering.sec_silver`, `ingestion.factors.build_silver` | `silver_*.parquet` |
| gold | `sentiment.gold_v2.GoldV2Builder` | `gold/sentiment/gold_sentiment_v2.parquet` (+ `.sha256`, manifest) |
| evaluate | `sentiment.evaluation` | `reports/tables/model_evaluation_phrasebank.json` |
| signals | `signals.pipeline.run_signals` | `gold/signals/{events,panel_signals,forward_returns}_v2.parquet`, analysis tables |
| backtest | `backtesting.pipeline.run_backtests` | `gold/backtest/daily_returns_v2.parquet`, summary tables |
| report | `reporting.report.generate`, `scripts/audit_coverage.py` | `reports/FINAL_RESEARCH_REPORT.md`, figures, `reports/run_manifest.json`, `docs/DATA_COVERAGE.md` |

Gold v2 scoring is resumable: per-text results are cached in `cache/sentiment_v2/` keyed by text SHA-256 and model configuration. `--gold-max-seconds N` stops after N seconds; re-running continues.

## 3. Data layers and contracts

**Bronze (append-only).** Never overwritten: `utils/bronze_io.py` raises `FileExistsError`. Legacy pre-4R files are the oldest version. Backups are in `D:\FinancialSentimentData\backups\2026-11-26_pre_phase4R\` (with checksums).

| Path | Content |
|---|---|
| `bronze/market_prices/` | yfinance daily OHLCV + adj close per symbol |
| `bronze/sec_edgar/<T>_filings.*.json`, `submissions/`, `documents/<T>/<acc>/<file>.gz` | complete 10-K/10-Q/8-K index (2019–2026, with 8-K items), raw submissions, primary documents, EX-99.1 / EX-13 exhibits, download manifests |
| `bronze/financial_news/` | Yahoo RSS, Ashraq archive, FNSPID extracts (licence + citation carried in each record) |
| `bronze/factors/` | Kenneth French daily FF3 + momentum ZIPs |
| `bronze/universe/` | S&P 500 historical components (MIT) + universe selection record |
| `bronze/benchmarks/` | Financial PhraseBank (if downloaded) |

**Silver.**

| Table | Key columns |
|---|---|
| `silver_market_prices` | ticker, trading_date, OHLC, adj_close, volume |
| `silver_sec_filings` | accession_number, form, items, document_nature, acceptance_timestamp_utc, actionable_trading_date, is_relevant_for_signals |
| `silver_sec_documents` | document_id, accession_number, role, section (full_text / mdna / risk_factors / earnings_press_release), text, word_count, raw_sha256, bronze_path, extractor_version |
| `silver_sec_section_coverage` | status of every expected section (found / too_short / not_found) |
| `silver_financial_news` | silver_hash, headline, publisher (null if unknown), source, licence, publication_timestamp_utc, timestamp_precision, actionable_trading_date, link_status, is_multi_ticker |
| `silver_factors_daily` | trading_date, mkt_rf, smb, hml, rf, mom (decimal) |

**Gold v2.** `gold_sentiment_v2`: one row per scored text unit with FinBERT probabilities and net score (NaN if not run), LM counts / percentages / tone (NaN without polarity words), n_tokens / n_chunks / n_chunks_scored / finbert_coverage, model revision, precision, LM dictionary SHA-256, extractor and scorer versions, licence, timestamps, PIT date, split tag. **Gold v1 (`gold_financial_sentiment.parquet`) is preserved unchanged and superseded.**

## 4. Point-in-time rules (FR-15)

`engineering/pit_aligner.py`:
* Second-precision timestamp before 09:30 ET on a session → that session. At or after 09:30, or a non-session day → the next session.
* Date-only timestamps (including `00:00:00 UTC` placeholders) → the first session strictly after the date.
* Missing timestamps → rejected.
* Beyond the price calendar → NYSE holiday rules. These are verified to reproduce the SPY calendar 2019–2026 exactly.

Returns: tradable windows start at the close of the actionable date. Model betas use days −250…−11 only. Signal z-scores use strictly earlier events only. Backtest weights formed at close *d* earn returns from *d+1*.

## 5. Signals (Phase 5)

`signals/events.py`:
* **Source groups:** news, sec_press_release (8-K Item 2.02 EX-99.1 proxy), sec_mdna, sec_risk, sec_8k, sec_periodic.
* **Event scores:** finbert_z, lm_z, combined_z (mean of available), unc_z, change_z (tone change vs the same ticker's previous same-form filing).
* **Daily panel:** exponentially decayed average (half-life 5, max age 21 sessions). NaN when there are no events.

`signals/returns.py`: market-model and FF4 abnormal returns (vectorised rolling OLS), tradable and reaction CARs for 1/3/5/10 days.

`signals/analysis.py`: event study with date-clustered SEs, tercile sorts, event regressions, cross-sectional rank IC with Newey-West t, tercile spreads, and FR-18 incremental regressions.

## 6. Backtesting (Phase 6)

`backtesting/engine.py`:
* Dollar-neutral long top-third / short bottom-third.
* Positions drift between rebalances.
* Commission + slippage on traded notional; daily short-borrow accrual.
* Gross and net returns.
* Metrics: annual return / vol, Sharpe, Sortino, max drawdown, Calmar, turnover, hit rate.
* FF4 regression with HAC errors; SPY beta and correlation; splits.
* Expanding-window walk-forward selection over a pre-declared grid.

All parameters are pre-declared in `config/default.yaml` (`signals`, `backtest`, `evaluation`) before results existed.

## 7. VectorBT

The SRS names Backtrader or VectorBT. The main Anaconda environment has NumPy 2.4, and numba (required by VectorBT) refuses to import with it. Changing the shared environment was rejected. The pandas engine is the primary implementation. VectorBT cross-validation runs in a separate conda environment, `alpha-vbt` (`scripts/vectorbt_crosscheck.py`); results are in `reports/tables/vectorbt_crosscheck.json` when that environment is available.

## 8. Testing

```powershell
& C:\Users\PC\anaconda3\python.exe -m pytest tests -v --cov=alpha_engine --cov-report=term
```

Unit tests use constructed fixtures with known answers. Integration tests check invariants of the stored datasets (no duplicates, PIT ordering, calendars). See `FINAL_PROJECT_COMPLETION_REPORT.md` for the latest counts and coverage.
