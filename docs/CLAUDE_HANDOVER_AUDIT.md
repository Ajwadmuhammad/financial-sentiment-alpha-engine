# Claude Handover Audit — Multi-Source Financial Sentiment & Alpha Engine

**Audit date:** 2026-11-26
**Auditor:** Claude (handover from Google Antigravity)
**Mode:** Read-only. No project source, Bronze, Silver or Gold file was modified. The only file written to the project is this report. All verification scripts ran from a scratch directory outside the project. Silver was rebuilt into a **copy** of Bronze, and that copy was deleted afterwards.

---

## 0. Executive summary

| Question | Verified answer |
|---|---|
| Is Phase 4 genuinely complete? | **No, it is PARTIALLY COMPLETE.** The FinBERT and LM classifiers run correctly and the Gold output is internally valid. However, the text they score is only headlines and SEC *metadata strings*. All 206 SEC rows score as identical "neutral, LM = 0", so they carry no information. |
| Can Phase 5 start on 2019–2025 data now? | **No.** The 2019–2025 window has **87 news headlines in total, all dated 2020-05-15 to 2020-06-04, for only 3 of the 8 tickers**. It also has 144 SEC rows whose sentiment is a constant. Any signal or backtest built on that would be meaningless. |
| Do tests pass? | **Yes: 47/47 pass** (Anaconda Python 3.13.9, pytest 8.4.2, 201.7 s). However, about half are integration checks against hard-coded live-data row counts. They do not catch the problems listed below. |
| Is there a look-ahead bug? | **Yes, one confirmed.** All 87 archive news items have date-only timestamps, which are read as 00:00 UTC. That makes them actionable at the open of their own publication date, even if the story appeared later that day. |
| Is any pipeline step destructive? | **Yes.** `scripts/run_ingestion.py`, through `IngestionCoordinator`, would **overwrite** Bronze price files truncated to 2024 and would overwrite Bronze news JSON. The RSS items in those files cannot be re-downloaded. Its SEC step also crashes (wrong keyword argument). **Do not run it.** |
| Overall completion | **≈ 42 %** (weighted; see §8). |

---

## 1. Environment findings

| Item | Finding |
|---|---|
| Working interpreter | `C:\Users\PC\anaconda3\python.exe` (Python 3.13.9). The `python` on PATH (`C:\Program Files\Python313`, 3.13.7) **has no pandas, torch or duckdb**, so `python scripts/...` fails from a plain shell. This is not documented anywhere. |
| Package install | `alpha_engine` 0.1.0 is installed in editable/development mode in Anaconda and resolves to `D:\FinancialSentimentProject\src`. |
| torch | 2.14.1**+cpu**. No CUDA. `torch.cuda` is not used. ✅ |
| transformers | 5.19.0. `ProsusAI/finbert` weights are cached in `~/.cache/huggingface/hub`. ✅ |
| pandas / pyarrow / duckdb | 2.3.3 / 21.0.0 / 2.0.1 ✅ |
| pytz, pydantic, yfinance | Installed in the *user* site-packages (`AppData\Roaming\Python\Python313`). **`pytz` is imported by `pit_aligner.py` but is missing from `requirements.txt` and `pyproject.toml`.** |
| **vectorbt** | **Not installed.** In addition, `numba` is installed but **fails to import**: "Numba needs NumPy 2.3 or less. Got NumPy 2.4". VectorBT depends on numba, so Phase 6 cannot use VectorBT without changing NumPy in the shared Anaconda base environment. That is risky (see §7). |
| Sub-package `__init__.py` | Missing in `config/`, `engineering/`, `ingestion/`, `sentiment/` and `utils/`. Imports still work as implicit namespace packages. `PHASE4_SENTIMENT_REPORT.md` claims `sentiment/__init__.py` was created, but it does not exist. |
| Empty packages | `signals/`, `backtesting/` and `reporting/` exist as **empty directories**. The README describes them as if they were implemented. |
| Git | The project is **not a git repository**, so there is no change history or rollback. |

---

## 2. Files inspected

**Docs:** `README.md`, `PROJECT_STATUS.md`, `docs/ARCHITECTURE.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/FEASIBILITY_REPORT.md`, `docs/DATA_QUALITY_REPORT.md`, `docs/PIT_VERIFICATION_REPORT.md`, `docs/PHASE4_SENTIMENT_REPORT.md`
**Config:** `config/default.yaml`, `pyproject.toml`, `requirements.txt`, `.env.example`
**Source (all 16 modules, 2,186 lines):** `config/settings.py`; `utils/logging.py`, `utils/rate_limiter.py`; `ingestion/coordinator.py`, `sec_edgar.py`, `market_prices.py`, `extended_market_prices.py`, `financial_news.py`, `reddit_discourse.py`; `engineering/cleaner.py`, `entity_mapper.py`, `pit_aligner.py`; `sentiment/engine.py`, `finbert_model.py`, `loughran_mcdonald.py`
**Scripts:** `health_check.py`, `run_ingestion.py`, `run_full_sentiment.py`, `audit_silver.py`, `audit_gold_sentiment.py`, `check_hf_duckdb.py`, `check_lm_links.py`, `scrape_sraf.py`
**Tests:** `tests/unit/test_config.py`, `test_ingestion.py`, `test_sentiment.py`, `test_silver_engineering.py`, `test_storage_foundation.py`
**Data:** every file under `D:\FinancialSentimentData` (41 files) plus `logs/alpha_engine.log`

---

## 3. Verified data inventory (actual files, actual counts)

### 3.1 Bronze

| Dataset | Files | Rows | Date range | 2019–2025 rows | 2026 rows | Notes |
|---|---|---|---|---|---|---|
| Market prices (yfinance) | 9 Parquet + 9 meta JSON | 17,856 (1,984 × 9) | 2019-01-02 → 2026-11-20 | **15,840** (1,760 × 9) | 2,016 | 0 nulls, 0 duplicate dates. Includes `adj_close`. ✅ |
| SEC EDGAR (metadata only) | 8 JSON | 206 | filed 2020-01-31 → 2026-11 | **144** | 62 | **No 2019 filings.** **No filing text downloaded.** See 3.4. |
| Financial news | 8 JSON | 234 | 2020-05-15 → 2026-11-21 | **87** | 147 | Headlines only. **No article bodies.** See 3.5. |
| Reddit | — (no files in `bronze/reddit`) | 0 | — | 0 | 0 | No credentials. |
| Earnings-call transcripts | — | 0 | — | 0 | 0 | None. Correctly *not* fabricated. |

### 3.2 Silver

| File | Shape | Duplicates | Null actionable dates | Reproducible from Bronze? |
|---|---|---|---|---|
| `silver_market_prices.parquet` | 17,856 × 18 | 0 | n/a | **Yes, identical** (rebuilt in scratch copy) |
| `silver_sec_filings.parquet` | 206 × 17 | 0 (hash and accession) | 0 | **Yes, identical** |
| `silver_financial_news.parquet` | 234 × 12 | 0 by `silver_hash`, but **16 duplicate headlines/URLs across tickers** | 0 | **Yes, identical** |

There is **no script** that runs `SilverDataCleaner.run_all()`. Silver can only be reproduced by calling the class by hand.

### 3.3 Gold

`gold/sentiment/gold_financial_sentiment.parquet` has **440 rows × 22 columns**.

| Check | Result |
|---|---|
| Sources | SEC_EDGAR 206 · Yahoo_Finance_RSS 147 · Ashraq archive 87 |
| Period tags | historical_research_2019_2025: 231 · extended_2026: 209 |
| Duplicate / null `record_id` | 0 / 0 |
| 1:1 lineage with Silver | Every Gold id is in Silver and every Silver id is in Gold. All actionable dates match. ✅ |
| FinBERT probabilities | Each value is in [0, 1]. The three probabilities sum to 0.9999–1.0001. ✅ |
| `lm_sentiment_score` | Within [−1, 1]. ✅ |
| FinBERT reproducibility | 30 random rows re-scored: **max probability difference 0.0000, 0 label mismatches** (7.6 s on CPU). ✅ |
| LM reproducibility | All 234 news rows recomputed: **0 mismatches**. ✅ |
| **SEC rows** | **All 206 are labelled `neutral`, and all 206 have LM score = 0.** There are only **10 distinct input strings**, for example `"SEC_Regulatory_Filing. Form 10-Q: 10-Q"`. These rows contain **no sentiment information**. |
| News rows | 234 headlines with a mean of **11.8 words**. 58 of 234 have a non-zero LM score. |
| Missing column | `lm_complexity_count` is computed by the classifier but **dropped** before Gold. `lm_superfluous_count` is always null. |

### 3.4 SEC EDGAR detail

| Year | Filings (8 tickers) | Composition |
|---|---|---|
| 2019 | **0** | — |
| 2020–2023 | 8 per year | **10-K only** (1 per ticker per year) |
| 2024 | 32 | 10-K + 10-Q |
| 2025 | 80 | 10-K + 10-Q + **all 8-Ks in the historical window (48)** |
| 2026 | 62 | extended period |

* The cause is the per-form cap `max_filings_per_type_hist=6` applied newest-first. The six most recent 8-Ks and 10-Qs consume the whole historical quota, so 2019–2023 contains almost nothing except annual 10-Ks.
* **Every 8-K is labelled "Potential Item 2.02 Earnings Release"** without checking which items it reports. The submissions API's `items` field is not captured, so most of these 8-Ks are probably *not* earnings releases.
* Acceptance timestamps are genuine UTC. The hour histogram is consistent with 06:00–22:00 ET EDGAR hours, so the UTC→ET conversion in PIT is correct.

### 3.5 Financial news detail

| Property | Finding |
|---|---|
| Article body | **Absent.** RSS stores `<title>` only. The archive query selects `headline` only. |
| Publisher (RSS) | Hard-coded `"Yahoo Finance / Media Partner"` for all 147 rows. **Not the real publisher.** |
| Publisher (archive) | Real values (TalkMarkets 37, GuruFocus 30, Zacks 20). |
| Historical coverage | Archive query used `ORDER BY date DESC LIMIT 50` per ticker. The result is **AAPL 32, JPM 50, XOM 5** items, all from **2020-05-15 → 2020-06-04**. **MSFT, NVDA, AMZN, JNJ and TSLA have zero historical news.** 2019 and **2020-07 → 2025-12 have zero news**. `DATA_QUALITY_REPORT.md` states the earliest news date is "2018-09-15", which is **false**. |
| Relevance to ticker | **Not checked anywhere.** Only **17/87 archive** and **62/147 RSS** headlines mention the company or ticker. Examples filed under AAPL include "Kroger: Capital Preservation…" and "Is Dell Stock Really Cheap?". |
| Cross-ticker duplicates | 9 stories appear under 2–4 tickers each (16 extra rows). They are counted separately per ticker with no "multi-ticker" flag. Dedup is per-ticker only. |
| Encoding | ~~Mojibake in many headlines~~ **Corrected 2026-11-26:** not a data defect. Bronze and Silver hold correct Unicode (e.g. `’`); the `�` came from the Windows console code page during the audit. 0 rows contain U+FFFD or mojibake sequences. |
| 2026 exclusion | `period_tag` is correct for all rows. However, nothing downstream filters by it yet, and Gold mixes both periods in one file. |
| RSS persistence | Each ingestion run **overwrites** `{ticker}_news.json`. RSS returns only about the last 20 items, so earlier RSS history is lost on every re-run. |

---

## 4. Point-in-time (PIT) verification

`pit_aligner.py` implements exactly the stated rule. It was verified by code reading, by the 10 PIT unit tests, and by extra probes against the real SPY calendar:

| Probe | Result | Correct? |
|---|---|---|
| 2019-07-03 09:29:59 ET | 2019-07-03 | ✅ |
| 2019-07-03 09:30:00 ET (07-04 holiday) | 2019-07-05 | ✅ |
| Fri 2020-03-06 20:00 ET | Mon 2020-03-09 | ✅ |
| Sun 2021-03-14 (DST change) | 2021-03-15 | ✅ |
| Missing/invalid timestamp | `None`, and the cleaner rejects it | ✅ |
| **Date-only archive stamp `2020-05-28 00:00:00`** | **2020-05-28** | ❌ **Look-ahead.** 00:00 UTC is 20:00 ET of the *previous* day, so a story published at, say, 14:00 ET on 05-28 becomes tradable at the 05-28 open. Date-only stamps must be treated as end-of-day, giving the next session. Affects **all 87 historical news rows**. |

Other PIT notes:
* 120 news rows (live 2026 RSS) are actionable on **2026-11-23**, a date beyond the price calendar. It was projected with a weekday rule that ignores holidays. This only affects the extended period.
* `DATA_QUALITY_REPORT.md` and `PROJECT_STATUS.md` still describe a **16:00** cutoff, while the code and `PIT_VERIFICATION_REPORT.md` use **09:30**. The code is right and those docs are stale.
* The convention assumes **execution at the open** of the actionable date. Phase 5 must therefore measure returns from the **open** of the actionable date (or close of D-1 → close of D with care), never close(D-1)→close(D) using a signal dated D that arrived intraday.

---

## 5. Test results

```
Interpreter: C:\Users\PC\anaconda3\python.exe (3.13.9), pytest 8.4.2
47 collected — 47 passed — 0 failed — 0 skipped — 201.68 s
```

| File | Tests | Kind |
|---|---|---|
| test_config.py | 3 | unit |
| test_ingestion.py | 6 | 1 unit, 5 **live-data integration**. Reads real Bronze, asserts `len == 1984`. The Reddit test calls the real ingestor. |
| test_sentiment.py | 24 | 12 unit (FinBERT and LM behaviour), 12 **live-Gold integration** |
| test_silver_engineering.py | 12 | 10 PIT unit, 2 integration (assert exactly 17,856 / 206 / 234 rows) |
| test_storage_foundation.py | 2 | unit |

Test-suite weaknesses:
* Docs give contradictory counts: "12 tests" (Phase 4 report), "19/19" (status), "23 tests" (PIT report). The real count is 47. `docs/PHASE4_TEST_RESULTS.md` is referenced but **does not exist**.
* There are **no tests** for: date-only timestamps, news relevance, cross-ticker duplicates, `IngestionCoordinator` (which would have caught the TypeError), `SilverDataCleaner` on fixtures, or the SEC metadata-only limitation.
* Hard-coded row counts mean any legitimate re-ingestion will "fail" tests even when correct.
* Tests write to the real log file and create `bronze/reddit/` in the real data root.

---

## 6. Phase-by-phase classification

| Phase | Status | Implemented | Tested | Operational | Evidence / gaps |
|---|---|---|---|---|---|
| **0 Architecture & feasibility** | **COMPLETE** | ✅ | n/a | ✅ | CPU-only stack confirmed (torch +cpu), DuckDB + Parquet in use. VectorBT was only *planned* and is not installable as-is (numba/NumPy conflict). |
| **1 Foundation** | **COMPLETE (minor defects)** | ✅ | ✅ | ✅ | Config, logging and directories work, and `health_check.py` logic is sound. Defects: `pytz` missing from requirements; `default.yaml`/`settings.py` `date_range` says **2022–2024**, not 2019–2025; the working interpreter is undocumented; no git. |
| **2 Ingestion** | **PARTIALLY COMPLETE** | ✅ | partly | partly | **Prices: complete.** **SEC: metadata only, no text, 0 filings in 2019, only 10-Ks 2020–23, 8-Ks mislabelled.** **News: headlines only, 87 historical rows over 3 weeks for 3 tickers, no relevance check, fake RSS publisher.** **Coordinator broken** (`max_filings_per_type` TypeError, `end_year=2024`, destructive overwrite). The log also shows an earlier `max_scan_batches` TypeError, a sign of code drift. |
| ↳ Reddit | **BLOCKED** | ✅ | graceful-skip only | ❌ | No OAuth credentials. Historical 2019–2025 Reddit is not available from the official API anyway. |
| ↳ Earnings transcripts | **BLOCKED** | — | — | ❌ | No free verbatim source. Properly documented, and nothing was fabricated. |
| **3 Data engineering** | **PARTIALLY COMPLETE** | ✅ | ✅ (PIT) | ✅ | Silver reproduces identically from Bronze, the PIT rule is correct for timestamped data, and entity mapping is complete. Gaps: **date-only look-ahead bug**; no relevance filter; cross-ticker duplicates; mojibake; no runner script; DQ report has false figures. |
| **4 Sentiment** | **PARTIALLY COMPLETE** | ✅ | ✅ | ✅ (technically) | Both models load and run on CPU, their outputs are reproducible and within valid ranges, and incremental dedup works. However: **SEC sentiment scored on metadata strings, so it is a constant**; news uses **headlines only**; `classify_long_document` exists but is **never used**; `lm_complexity_count` is dropped; Gold has no model or dictionary hash for provenance. The Phase 4 report contains factual errors (GNews/NewsAPI, GOOGL, a non-existent `__init__.py`). |
| **5 Signal analysis** | **NOT COMPLETE** (not started) | ❌ | ❌ | ❌ | `signals/` is empty. It is also **blocked in substance** by the data gaps above. |
| **6 Backtesting** | **NOT COMPLETE** (not started) | ❌ | ❌ | ❌ | `backtesting/` is empty, vectorbt is not installed, and numba is broken with NumPy 2.4. |
| **7 Reporting** | **NOT COMPLETE** (not started) | ❌ | ❌ | ❌ | `reporting/` is empty. The traceability matrix is out of date (REQ-05/06 still "Scheduled"). |

---

## 7. Critical problems, in priority order

| # | Severity | Problem | Location |
|---|---|---|---|
| C1 | **Critical (research validity)** | The 2019–2025 text corpus is too thin for any signal study: 87 headlines in 3 weeks for 3 tickers, and SEC sentiment is a constant. | Bronze news / SEC, `financial_news.py`, `sec_edgar.py`, `engine.py` |
| C2 | **Critical (look-ahead)** | Date-only news timestamps become actionable on their own date. | `pit_aligner.py` (`parse_to_utc_datetime` / `calculate_actionable_trading_date`), `cleaner.py` |
| C3 | **Critical (data safety)** | `run_ingestion.py` → `IngestionCoordinator` would overwrite Bronze prices (truncated to 2024) and news, and crashes on SEC. Ingestors write Bronze files in place with no snapshot. | `coordinator.py`, `scripts/run_ingestion.py`, all ingestors |
| C4 | High | SEC sentiment input is metadata, not filing text. 8-Ks are labelled earnings releases without checking items. | `sec_edgar.py`, `engine.py` |
| C5 | High | No news relevance filter, no real publisher for RSS, cross-ticker duplicates are not flagged. | `financial_news.py`, `cleaner.py` |
| C6 | High (Phase 6) | VectorBT not installable: numba requires NumPy ≤ 2.3, but the environment has 2.4. Changing base Anaconda NumPy may break other packages. | environment |
| C7 | Medium | Docs contradict the code and each other (16:00 vs 09:30 cutoff, test counts, news start date, GOOGL vs NVDA, GNews/NewsAPI, phase status). | `PROJECT_STATUS.md`, `docs/*.md`, `README.md` |
| C8 | Medium | Config research window says 2022–2024. `pytz` is undeclared. The working interpreter is undocumented. | `config/default.yaml`, `settings.py`, `requirements.txt`, `pyproject.toml`, `README.md` |
| C9 | Low | `lm_complexity_count` dropped; LM silently returns zeros if the dictionary is missing (only a warning); brittle hard-coded test counts. (The "mojibake" item was a console display artefact; retracted.) | `engine.py`, `loughran_mcdonald.py`, tests |

> **Status update (2026-11-26, Phase 4R Stage A):** C2 fixed, C3 fixed, C8 fixed, hard-coded test counts replaced. See `docs/PHASE4R_PROGRESS.md`.

---

## 8. Completion estimate

The estimate is a weighted score. Each phase's weight reflects its share of the project scope. Within each phase, credit is given for verified implementation **and** for operational fitness for the 2019–2025 research goal.

| Phase | Weight | Credit | Weighted | Reason |
|---|---|---|---|---|
| 0 Architecture | 5 % | 100 % | 5.0 | Done |
| 1 Foundation | 10 % | 90 % | 9.0 | Minor config/dependency defects |
| 2 Ingestion | 20 % | 45 % | 9.0 | Prices 100 %; SEC ~35 % (sparse, no text); news ~15 % (3 weeks of headlines); Reddit and transcripts blocked (scored 0, but they are external blockers) |
| 3 Engineering | 15 % | 75 % | 11.25 | Works and reproduces; PIT bug; no relevance/dup handling |
| 4 Sentiment | 15 % | 50 % | 7.5 | Models verified; inputs inadequate; SEC output is constant |
| 5 Signals | 15 % | 0 % | 0 | Not started |
| 6 Backtesting | 12 % | 0 % | 0 | Not started; dependency blocked |
| 7 Reporting | 8 % | 0 % | 0 | Not started |
| **Total** | 100 % | | **≈ 42 %** | |

Earlier documents implied "Phase 4 complete", which would put the project at about 65 %. The difference is mainly the data-sufficiency gap in Phases 2 and 4.

---

## 9. Recommended next development task

**Do not start Phase 5 yet.** The next task should be **"Phase 4R — Data Remediation & Sentiment Re-run"**. It should be done in this order, and each step is independently reviewable:

1. **Safety first (C3).** Make every ingestor write Bronze as a new timestamped snapshot (e.g. `AAPL_news_20261126.json`) instead of overwriting. Fix the `IngestionCoordinator` kwargs and its default `end_year` (→ 2025, with 2026 kept as a separate tagged pull). Back up the current Bronze to `D:\FinancialSentimentData\bronze_backup_2026-11-26\` before any new ingestion.
2. **PIT fix (C2).** Detect date-only timestamps (`00:00:00` with no time component in the raw source, or a source-level flag) and map them to the **next trading session** after that date. Add unit tests. Rebuild Silver.
3. **SEC full text (C1, C4).** For every 10-K, 10-Q and 8-K filed 2019-01-01 → 2025-12-31 (removing the per-form cap and paging older submission files), download the primary document within SEC's 10 req/s limit (use ≤ 6). Store it in Bronze as compressed raw HTML. Capture the submissions `items` field and label **only Item 2.02 8-Ks** as earnings releases, and fetch their EX-99.1 press release. Extract clean text (BeautifulSoup is already a dependency). Where possible, extract the MD&A (10-K Item 7 / 10-Q Item 2) and Risk Factors sections.
   *CPU budget:* about 8 tickers × 7 years × ~4 periodic filings ≈ 224 periodic filings, plus Item 2.02 8-Ks (~224). Run LM on full text (fast). Run FinBERT only on MD&A / press-release sections, chunked, at 2 threads. That should take a few hours and can run overnight, resumable via the existing hash cache.
4. **Historical news (C1, C5).**
   (a) Remove `LIMIT 50` and pull the **entire** Ashraq archive for all 8 tickers. Then report the true coverage, which appears to end around mid-2020.
   (b) Evaluate a genuinely free 2020–2023 source such as the public **FNSPID** dataset (Hugging Face, ticker-tagged news to 2023). It must be **verified for licence, schema and coverage before use**; nothing will be assumed.
   (c) Add a relevance filter (headline or body mentions the ticker, company name or alias list), a `relevance_score` and an `is_multi_ticker` flag, plus mojibake repair.
   (d) Stop hard-coding the RSS publisher: parse `<source>` if present, otherwise store `null`.
   (e) Any remaining gap (likely 2024–2025 news) will be **documented, not filled**.
5. **Sentiment re-run (Phase 4 completion).** Score full SEC text and the expanded news through the existing classifiers. Use `classify_long_document` for long texts. Add `lm_complexity_count`, `text_source` (`headline` / `body` / `sec_section`), `word_count` and `dictionary_version`. Write to a **new versioned Gold file** (`gold_financial_sentiment_v2.parquet`) and keep v1 untouched.
6. **Docs and config hygiene (C7, C8).** Correct the reports, set `date_range` to 2019–2025, add `pytz`, document the Anaconda interpreter, and replace hard-coded test counts with invariant checks.
7. **Decide on backtesting tooling (C6).** Either create a **separate conda env** for vectorbt (NumPy ≤ 2.3) or implement a lightweight vectorised pandas backtester inside `backtesting/` with no new dependencies. I recommend the pandas backtester, because it avoids touching the shared environment. This decision is needed before Phase 6, not now.

Phase 5 begins only after step 5 produces a Gold v2 with a documented, non-trivial 2019–2025 sample per ticker.

### 9.1 Exact files expected to change (pending approval)

| File | Change |
|---|---|
| `src/alpha_engine/engineering/pit_aligner.py` | Date-only timestamp handling (next session) |
| `src/alpha_engine/engineering/cleaner.py` | Pass date-only flag, relevance filter, multi-ticker flag, mojibake fix, SEC text fields |
| `src/alpha_engine/ingestion/sec_edgar.py` | Remove caps, page older files, capture `items`, correct 8-K labelling, download and store filing documents, snapshot writes |
| `src/alpha_engine/ingestion/financial_news.py` | Full archive pull, real publisher, snapshot writes, optional additional free source |
| `src/alpha_engine/ingestion/coordinator.py` | Fix kwargs and year defaults, non-destructive behaviour |
| `src/alpha_engine/ingestion/market_prices.py`, `extended_market_prices.py` | Snapshot writes (no overwrite). Possibly merge the two near-duplicate modules. |
| `src/alpha_engine/sentiment/engine.py` | Full-text and section scoring, long-doc path, new columns, versioned Gold output |
| `src/alpha_engine/sentiment/loughran_mcdonald.py` | Raise (not warn) when the dictionary is missing |
| **New:** `src/alpha_engine/ingestion/sec_documents.py` | Filing document fetch and text/section extraction |
| **New:** `src/alpha_engine/engineering/relevance.py` | Ticker/company relevance scoring |
| **New:** `scripts/run_silver.py`, `scripts/backup_bronze.py` | Reproducible Silver build, Bronze backup |
| `scripts/run_ingestion.py`, `scripts/run_full_sentiment.py` | Safe defaults, explicit periods |
| `config/default.yaml`, `src/alpha_engine/config/settings.py` | 2019–2025 research window, separate extended window |
| `requirements.txt`, `pyproject.toml` | Add `pytz` |
| `tests/unit/test_silver_engineering.py`, `test_sentiment.py`, `test_ingestion.py` + new `test_relevance.py`, `test_sec_documents.py`, `test_coordinator.py` | New and updated tests, removing hard-coded counts |
| `README.md`, `PROJECT_STATUS.md`, `docs/DATA_QUALITY_REPORT.md`, `docs/PHASE4_SENTIMENT_REPORT.md`, `docs/PIT_VERIFICATION_REPORT.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/ARCHITECTURE.md` | Corrections |

### 9.2 Estimated implementation steps

1. Back up Bronze and add snapshot-write behaviour plus coordinator fixes, with tests. *(small)*
2. Fix the PIT date-only rule, add tests, rebuild Silver, and diff against current Silver. *(small)*
3. Build the SEC document fetcher and section extractor, with tests on saved fixtures. *(medium)*
4. Run the SEC 2019–2025 full ingestion in the background, rate-limited and resumable. *(long-running, ~1–2 h network)*
5. Pull the full news archive, evaluate an extra free source, and add the relevance/dup/publisher fixes, with tests. *(medium)*
6. Re-run Silver, then Gold v2 sentiment at 2 threads overnight, resumable. *(long-running, several hours CPU)*
7. Write a Gold v2 audit (coverage per ticker per year, range checks, lineage) and document the remaining gaps. *(small)*
8. Correct all docs, config and requirements. *(small)*
9. Hand back for review, then begin Phase 5.

---

## 10. What is genuinely working (keep, do not rebuild)

* Market price ingestion and Silver prices: complete, clean, and reproducible.
* `PointInTimeAligner` core logic (apart from the date-only case) and its tests.
* `EntityMapper` (CIKs verified against SEC mapping for all 8 tickers + SPY).
* `SilverDataCleaner`: deterministic and reproducible.
* `FinBertClassifier` and `LoughranMcDonaldClassifier`: correct label mapping (0 = positive, 1 = negative, 2 = neutral), correct handling of LM negative-year (removed-word) flags, and reproducible outputs.
* `SentimentProcessingEngine` incremental and dedup design.
* The honest handling of transcripts and Reddit: nothing was fabricated.
