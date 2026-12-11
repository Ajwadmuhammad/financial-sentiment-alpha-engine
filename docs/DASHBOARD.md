# Research Dashboard

A read-only Streamlit dashboard over the pipeline's stored outputs. It never writes data, never runs the pipeline and never loads FinBERT.

## Launch

From the project root (`D:\FinancialSentimentProject`):

```powershell
& C:\Users\PC\anaconda3\python.exe -m streamlit run dashboard\app.py
```

Then open http://localhost:8501. The server binds to `localhost` only (`.streamlit/config.toml`). Stop it with Ctrl+C. Dependencies are listed in `requirements-dashboard.txt`; all are already installed in the Anaconda environment.

## Layout

```
dashboard/
  app.py           entry point: sidebar navigation, data-status panel, per-page error containment
  data.py          read-only data access (DuckDB over Parquet), caching, readiness gating
  ui.py            theme, KPI cards, status pills, "not yet available" notices, Plotly template
  views/           overview, market, sentiment, signals, backtest, sources, reports
.streamlit/config.toml   dark theme; localhost-only server
tests/dashboard/         headless page tests (Streamlit AppTest)
```

## Data dependencies and readiness

| Page | Reads | Available when |
|---|---|---|
| Overview | prices, universe, Gold v2 manifest; Gold v2 / panel / backtest daily for its charts | KPIs and status now; charts after the final pipeline run |
| Market Analysis | `silver_market_prices` | **now** (final data) |
| Sentiment Intelligence | `gold_sentiment_v2`, `silver_financial_news` | headlines now; sentiment after Gold v2 completes |
| Alpha Signals | `panel_signals_v2`, `forward_returns_v2`, `reports/tables/panel_*.csv` | after Gold v2 + signals stage |
| Backtesting | `daily_returns_v2`, `reports/tables/backtest_summary.csv`, `cost_sensitivity.csv`, `walk_forward_choices.csv` | after the backtest stage |
| Data Sources | Silver filings, section coverage, news, factors, prices, Bronze Reddit folder, universe | **now** (final data) |
| Research Reports | `reports/FINAL_RESEARCH_REPORT.md`, `reports/run_manifest.json`, `docs/*.md` | project documents now; final report after the report stage |

**Gating rule (`data.readiness`).**
1. Gold v2 is final only when `gold_sentiment_v2_manifest.json` says `"complete": true`. Until then the Gold v2 Parquet is never opened.
2. Signals are final only if `events_v2` and `panel_signals_v2` are newer than the final Gold v2 file.
3. The backtest is final only if `daily_returns_v2` is newer than the signals.
4. The report is final only if `FINAL_RESEARCH_REPORT.md` is newer than the backtest.

Outputs left from development runs on incomplete data are therefore never displayed. Once the pipeline is re-run on the final Gold v2, every page switches to results automatically. Use **Refresh data** in the sidebar, or wait about a minute for the status cache to expire.

While scoring runs, the sidebar shows how many texts are scored so far. This is a directory listing of the scoring cache; no cache file is opened.

## Performance

* DuckDB queries select only the needed columns and rows.
* Results are cached with `st.cache_data`; the DuckDB connection is cached with `st.cache_resource` and limited to 2 threads.
* Reopening a page reuses the cache, and no model is loaded.

## Tests

```powershell
& C:\Users\PC\anaconda3\python.exe -m pytest tests\dashboard -q
```

* `test_dashboard_pages.py` renders every page and the app entry point headlessly against the current data. It also checks that incomplete Gold v2 is never marked final.
* `test_dashboard_final_branches.py` renders the "final results" branches against small synthetic fixtures in a temporary folder. The real Gold v2 is never opened.
