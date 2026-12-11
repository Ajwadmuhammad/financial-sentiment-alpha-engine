# AI Context Handoff — Financial Sentiment Alpha Project

_Last updated: 3 December 2026. Paste this file to any AI assistant so it can pick up the project without re-discovering everything._

---

## 1. What the project is

A research pipeline and dashboard that asks: **does the mood (sentiment) of company news and SEC filings predict next-week stock returns for 30 large US companies?**

- **Universe:** 30 S&P 500 companies chosen as of 1 Jan 2019 (see `docs/UNIVERSE_SELECTION.md`), plus SPY as the benchmark.
- **Period:** 2019 → today (updated daily).
- **Author:** a student project (Nixor College). The user is not a professional quant: **explain things in plain English**.

## 2. Where things live

| Path | What |
|---|---|
| `D:\FinancialSentimentProject` | Code (package `src/alpha_engine`), `config/`, `scripts/`, `tests/`, `dashboard/`, `docs/`, `reports/` |
| `D:\FinancialSentimentData` | Data: `bronze/` (raw), `silver/` (cleaned), `gold/` (scored), `backups/`, `cache/`, `logs/` |
| `PROJECT_STATUS.md`, `FINAL_PROJECT_COMPLETION_REPORT.md` | Overall status |
| `docs/ARCHITECTURE.md`, `docs/TECHNICAL_DOCUMENTATION.md` | How the pipeline works |
| `docs/DATA_COVERAGE.md`, `docs/DATA_QUALITY_REPORT.md`, `docs/SOURCE_DECISION_LOG.md` | Data sources, gaps, decisions |
| `docs/DASHBOARD.md` | Dashboard notes |
| `.env` | API keys. **Never print, log or display it.** |

- **Python:** `C:\Users\PC\anaconda3\python.exe` (the main Anaconda env). **Do not change that environment without a good reason.**
- **Tests:** `python -m pytest`. The last full run gave 187 passed (takes about 12 minutes).
- **Windows note:** don't pipe scripts into `python -` (it hangs). Use `python -c "..."` or a script file.

## 3. Pipeline (plain English)

1. **Bronze (raw):** SEC filings (10-K, 10-Q, 8-K) from EDGAR, plus news. News comes from the free Ashraq and FNSPID archives for 2019–2023, and from Finnhub and Yahoo Finance RSS daily since 3 Dec 2025. Prices come from Yahoo Finance (yfinance). Factor data is Fama–French from the Kenneth French Data Library.
2. **Silver (cleaned):**
   - Text is split into units: headlines, MD&A, risk factors, and earnings press releases (8-K Item 2.02).
   - Each news item is linked to its company as matched, ambiguous or unrelated. Only matched items are used.
   - **Point-in-time rule:** a text counts only from the first trading day it could have been acted on (09:30 ET).
3. **Gold (scored):** each text gets two scores.
   - **FinBERT** gives a net score (positive − negative, from −1 to +1). Long texts are sampled in up to 6 windows.
   - The **Loughran–McDonald word list** gives a tone score and an uncertainty-word share.
4. **Signals:** a daily score for each company, z-scored against that company's own history. Each text's weight halves every 5 trading days and drops out after 21. A company with no recent text has a blank score, not zero. Signal families: `combined` (the main one: news + SEC), news, sec, finbert, lm, uncertainty, tone_change, news_summary.
5. **Backtest:**
   - Rebalanced every 5 days. Buy the top third (10 companies) and sell short the bottom third (10). Dollar-neutral.
   - Costs: 6 bp per side, plus 50 bp a year to borrow shares for the short side.
   - Periods: design 2019–22, test 2023–25, holdout 2026.
6. Storage is Parquet, queried with DuckDB.

## 4. Current results (be honest about these)

Sharpe ratio after costs, for each period (design / test / 2026 holdout):

| | Design 2019–22 | Test 2023–25 | 2026 |
|---|---|---|---|
| Strategy (main signal) | −0.82 (t −1.65) | +0.12 (t +0.52) | +0.85 (t +0.97) |
| SPY (buy & hold) | 0.66 | 1.43 | 0.22 |

**Conclusion:** none of these results is statistically convincing (all have |t| < 2, so they "could be luck"), and SPY beat the strategy in most periods. That is a valid research finding. Do not oversell it.

## 5. Known data gaps (never fill these with invented data)

- 11 of the 30 companies have no free news after 2020.
- No free news source covers Jan 2024 to Nov 2025.
- **Reddit:** API access was requested on 28 Nov 2026 and is still waiting for approval.
- **Earnings-call transcripts:** not used, because no source with a clear licence was found. The 8-K earnings press release is used instead.
- Fama–French factor data is published about 2 months late.
- Some filings have unusual section layouts. Wells Fargo's MD&A sits in an annual-report exhibit (handled). Citigroup, Intel and GE use cross-reference layouts for Risk Factors.

## 6. Dashboard

**Run it** (from the project folder), then open http://localhost:8501:

```powershell
C:\Users\PC\anaconda3\python.exe -m streamlit run dashboard\app.py
```

- **Stack:** Streamlit 1.51 and Plotly 6.3. Theme is in `.streamlit/config.toml`: a light, "professional software" look with primary colour `#1F4E8C`.
- **Code:**
  - `dashboard/app.py` sets up navigation and the sidebar.
  - `dashboard/ui.py` holds the palette, the Plotly template, the CSS, and helpers such as `header`, `kpi`, `chart`, `evidence_tag` and `pct`/`num`.
  - `dashboard/data.py` loads the data **read-only**.
  - `dashboard/views/*.py` holds one file per page.
- **Pages:**
  - **Results:** Overview, Strategy test, Signals.
  - **Data:** News mood, Prices, Data sources.
  - **Documents:** Reports.
- **Colours:** blue means positive / buy, orange means negative / sell.
- **Plain-English labels:** "Statistically convincing" means |t| ≥ 2; anything less shows "Could be luck".
- **Dashboard rules:** read datasets read-only; never show the incomplete Gold v2 file as final; never use sample or fabricated data.

## 7. Standing rules (the user's own words, must always be followed)

- "Never overwrite original Bronze records. Never delete backups. Never overwrite Gold v1. Store new versions separately. Use checksums for important generated datasets. Make downloads resumable where practical. Verify downloads before processing. Preserve source licences and attribution. Never invent data or silently fill missing records."
- "Do not change the main Anaconda environment without justification."
- Never print `.env` contents or API keys. The Finnhub key must never be logged, stored or displayed. Never ask the user to paste secrets in chat.

## 8. What has been done recently

- Finished FinBERT scoring of the Finnhub news summaries (the `news_summary` signal).
- A scheduled daily update task runs the pipeline, with its time limit raised to 3 hours.
- Made plain-English explainer slides covering data retrieval, formats, cleaning and each phase.
- Fixed a rounding bug: 30 companies × 1/3 now correctly gives 10, not 9.
- Redesigned the dashboard to look like professional software. All 7 pages were verified and the tests pass.

## 9. Open items / waiting on others

- Reddit API approval, then add Reddit as a source.
- A decision on a licensed source for earnings-call transcripts.
- Optional: a page-by-page walkthrough of the dashboard to help the user understand the results.

## 10. How to work with this user

- Use simple, plain English and avoid jargon. If you use a technical term, explain it.
- Say what you are doing, and report results honestly, including weak or negative ones.
