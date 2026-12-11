# Phase 4R — Data Remediation Progress Log

Plan source: `docs/REQUIREMENTS_RECONCILIATION.md` §7, approved 2026-11-26 with all recommended decisions (U-1 to U-7).

| Stage | Status |
|---|---|
| **A — Safety & hygiene** | **Complete** (2026-11-26) |
| **B — Data remediation** | **Complete except items awaiting decisions** (2026-11-27): B1 SEC ✔, B2 proxy ✔ / transcripts blocked (licence decision), B3 news ✔ / FNSPID awaiting download approval, B4 Reddit unavailable (no credentials), B5 factors ✔ |
| C — Sentiment completion | Not started |
| D — Docs & tests | Partly done (see A5, B6) |

Coverage figures are generated, not hand-typed: run `scripts/audit_coverage.py`, which writes `docs/DATA_COVERAGE.md`.

---

## Stage B — what changed (2026-11-26/27)

### B1 SEC EDGAR: full index, documents, text (FR-01, FR-07, FR-09)
* **New** `ingestion/sec_documents.py` (`SecDocumentIngestor`) and `scripts/run_sec_documents.py`:
  * Reads the complete submissions history, including the paginated older files.
  * Keeps **every** 10-K, 10-Q and 8-K filed 2019-01-01 → 2026-11-21. The pre-4R per-form cap of 6 is removed.
  * Records the 8-K `items` field.
* 8-K classification by items:
  * `2.02` → `SEC_8K_Item_2.02_Earnings_Release (NOT an earnings-call transcript)`; everything else → `SEC_8K_Current_Report`.
  * The pre-4R label "Potential Item 2.02" on every 8-K is gone.
  * Relevant for text signals: 10-K, 10-Q, and 8-Ks with items 2.02 / 1.01 / 2.01 / 5.02 / 7.01 / 8.01.
* Downloads:
  * The primary document of each relevant filing.
  * EX-99.1 press releases of Item 2.02 8-Ks.
  * EX-13 for 10-Ks, where present.
  * Write-once Bronze storage `bronze/sec_edgar/documents/<TICKER>/<accession>/<file>.gz`, plus a per-run manifest snapshot.
  * Raw submission JSON is also preserved (`bronze/sec_edgar/submissions/`).
  * All requests go through the ledgered client at 6 req/s with the `SEC_USER_AGENT` contact.
* **Result:** 1,124 filings indexed (was 206); 1,057 relevant; **1,346 documents stored, 0 failures** (71 MB compressed).
  * Per ticker: 8 10-Ks; 23–24 10-Qs; 69–229 8-Ks.
  * **2019 now covered** (it had zero filings before).
  * 294 genuine Item 2.02 earnings releases.
* **New** `engineering/sec_text.py` (extractor **v1.4**):
  * HTML → text: block-level line breaks, so styled split headings are rejoined; hidden inline-XBRL removed; numeric tables removed (digit ratio > 0.20); running page headers removed.
  * MD&A and Risk Factors are located by Item headings. Tables of contents cannot swallow sections.
  * Fallbacks: bare headings, JPMorgan's headingless "The following is Management's discussion and analysis…" opening, and running-header pages.
* **New** `engineering/sec_silver.py`:
  * Writes `silver_sec_documents.parquet`: one row per document section with cleaned text, PIT actionable date, raw SHA-256, and the Bronze path for lineage.
  * Writes `silver_sec_section_coverage.parquet`: the status of every expected section, including not-found ones.
  * Extraction uses 2 processes and is cached by raw-document hash plus extractor version.
* **Section detection quality** (after four fixes found by inspection and tests):
  * MD&A found in **100%** of 10-Ks and 10-Qs for all 8 tickers. 10-K Risk Factors 100%.
  * 10-Q Risk Factors are often legitimately absent or a one-line "no material changes" statement (e.g. XOM cross-references its 10-K). These are reported as `not_found` / `too_short`, never filled.
* Silver SEC filings gained `items`, `is_relevant_for_signals` and `report_date`.

### B2 Earnings-call transcripts (FR-02): blocked; labelled proxy built
* The proxy is EX-99.1 earnings press releases (`section = "earnings_press_release"`): 27–57 per ticker for 2019–2025. They are **earnings releases, not transcripts**.
* The transcript search is recorded in `docs/SOURCE_DECISION_LOG.md`:
  * The best free corpus (`kurry/sp500_earnings_transcripts`, ~26 calls per ticker for 2019 → May 2025) has Capital IQ provenance despite an MIT tag.
  * `jlh-ibm/earnings_call` covers only 2016–2020 (Eikon-sourced).
  * **Nothing was downloaded. Awaiting the owner/supervisor licence decision.**

### B3 News (FR-03, FR-08)
* `financial_news.py`:
  * One full scan of the Ashraq archive for all tickers (no `LIMIT 50`), restricted to the study windows.
  * The archive **ends 2020-06-04**. Since 2019 it holds JPM 2,374, AAPL 32, XOM 5, and **0 for MSFT, NVDA, AMZN, JNJ and TSLA**.
* RSS publisher: never invented. Null when the feed gives none, and legacy rows with the old hard-coded label are mapped to null.
* **New** `engineering/relevance.py` (FR-08), using conservative company alias lists:
  * `validated`: names the company.
  * `ambiguous`: names it, but ≥ 2 other universe companies or the headline is a list/roundup (fund-holding reports, "Zacks blog highlights").
  * `unrelated`: does not name the company.
  * Only `validated` rows may feed signals; all rows are kept.
* Cross-ticker stories are flagged (`story_key`, `story_ticker_count`, `is_multi_ticker`).
* Period tags come from the configured windows. RSS items after 2026-11-21 are tagged `outside_study_window`.
* **Result:** Silver news has 2,680 rows (2,380 in the research window), but only **350 validated research-window headlines, all JPM (2019–2020)**.
* FNSPID (CC BY-NC 4.0, second-precision timestamps, reportedly to 2023) is the only free candidate found for the 2020–2023 gap. It is a **5.73 GB download awaiting approval**.

### B3b FNSPID news (approved download, 2026-11-27)
* Downloaded `Stock_news/All_external.csv` (5,731,397,037 bytes; resumed 4 times). **SHA-256 verified** against the Hugging Face LFS object.
* **New** `scripts/extract_fnspid.py`, run in isolated mode (`-I`) using the csv module only:
  * 13,057,514 rows scanned.
  * Universe rows inside the window were written verbatim (all original columns plus licence and citation) as append-only Bronze news snapshots (`source = "FNSPID"`).
  * A scan summary was written to `bronze/financial_news/_source_summaries/`.
* **Findings:**
  * The file ends **2020-06**, not 2023.
  * About 99% of its timestamps are `00:00:00 UTC` placeholders.
  * MSFT has 0 rows.
  * JPM rows duplicate the Ashraq archive.
* **PIT fix triggered by this:** `detect_timestamp_precision` now treats any exact midnight (including `UTC`/`Z`/`+00:00` suffixes) as **date-only**. Otherwise FNSPID items would have been actionable on their own publication day. This is the conservative direction.
* **Cleaner:**
  * The cross-source dedup key now uses the US Eastern date for precise timestamps.
  * When duplicates collide, the copy with the more precise timestamp is kept.
  * New `article_text` and `licence` columns.
* **Result:** validated research-window headlines went from **350 → 2,557**: AAPL 222, AMZN 117, JNJ 312, JPM 350, NVDA 307, TSLA 1,072, XOM 177, **MSFT 0**. All are dated 2019-01 → 2020-06.
* The full 5.7 GB CSV is still at `D:\FinancialSentimentData\cache\downloads\fnspid\` pending the owner's OK to delete. It is re-downloadable and not part of Bronze.

### B4 Reddit (FR-04): unavailable
No credentials in `.env`. The coordinator reports `unavailable` on every run.

### B5 Factors (FR-05)
**New** `ingestion/factors.py`: Fama-French daily 3-factor + momentum from the Kenneth French Data Library. Bronze ZIP snapshots are preserved, and `silver_factors_daily.parquet` holds decimal returns for 2019-01-02 → 2026-09-30 with 0 nulls.

### B6 Coordinator and tests
* `coordinator.py`: the `sec` source now runs the full `SecDocumentIngestor` (or reports `unavailable` without `SEC_USER_AGENT`). A `factors` source was added.
* **New** `tests/unit/test_stage_b.py` (28 tests, all offline fixtures): 8-K classification, EDGAR index parsing, uncapped window and pagination, write-once downloads, HTML cleaning, split headings, running headers, TOC handling, headingless MD&A, subsection-not-terminating, relevance cases, French CSV parsing.
* **New** `scripts/audit_coverage.py` → `docs/DATA_COVERAGE.md`.
* Full suite (2026-11-27): **108 passed, 0 failed; line coverage 72%** (SRS target 70%).
* Final Silver SEC text: 254 MD&A sections (median 6,011 words), 175 Risk Factors, 289 press releases, 1,057 full texts; 13.1 M words in total.

---

## Stage A — what changed

### A1 Backup (FR-07)
* `D:\FinancialSentimentData\backups\2026-11-26_pre_phase4R\` holds a full copy of `bronze/`, `silver/` and `gold/` (38 files, 5.7 MB) with `SHA256SUMS.txt`. Checksums were verified identical to the originals. Nothing was deleted.

### A2 Non-destructive ingestion, request ledger, coordinator (FR-06, FR-07)
* **New** `utils/bronze_io.py`: every ingestor now writes a new timestamped snapshot `<TICKER>_<kind>.<YYYYMMDDTHHMMSSZ>.<ext>` and refuses to overwrite (`FileExistsError`). Pre-4R files keep their legacy names and are read as the oldest version.
* **New** `utils/http_client.py`: `LedgeredHttpClient` appends every attempt to a JSON-Lines ledger. It caches successful raw responses (gzip, content-addressed) so runs resume without repeat calls. It retries connection errors, 429 and 5xx with exponential backoff (honouring `Retry-After`), and does not retry other 4xx. `failed_requests()` lists what to resume. This will be used by the SEC work in B1.
* Ingestors patched: `market_prices.py`, `extended_market_prices.py`, `financial_news.py`, `sec_edgar.py` and `reddit_discourse.py` all write snapshots.
* `financial_news.py`: the RSS publisher is no longer hard-coded as "Yahoo Finance / Media Partner". It takes `<source>` when the feed provides one; otherwise `publisher = null` with `publisher_note = "not provided by RSS feed"`.
* `sec_edgar.py`: the User-Agent comes from `SEC_USER_AGENT` (env or `.env`). A clear `RuntimeError` is raised if it is missing. The rate limit comes from config (6 req/s).
* `coordinator.py` rewritten:
  * The broken `max_filings_per_type=` keyword is removed.
  * Windows come from config (2019 → extended end, not `end_year=2024`).
  * A `sources` subset can be selected.
  * A `source_status` is returned for every source, including "unavailable" for Reddit (no credentials) and transcripts (FR-02 blocked).
* `scripts/run_ingestion.py` is safe to run again (append-only). It takes `--sources` and `--tickers`.

### A3 Configuration, reproducibility, portability (U-2, FR-23, FR-25, NFR-03, §5.3)
* `config/default.yaml` and `settings.py`:
  * `research_period` is 2019-01-01..2025-12-31, replacing the incorrect 2022–2024.
  * `extended_period` is 2026-01-01..2026-11-21.
  * A new **pre-registered** `evaluation` block (registered 2026-11-26, before any results): `seed: 42`; in-sample 2019–2022; out-of-sample 2023–2025; final holdout = extended 2026; expanding yearly walk-forward; horizons 1/3/5/10.
  * New `sec` block.
* Paths are portable:
  * Config is located relative to the project (or via `ALPHA_ENGINE_CONFIG`).
  * The data root comes from `DATA_ROOT`, the YAML, or the default `<project>/../FinancialSentimentData`, which on this machine resolves to the same `D:\FinancialSentimentData`.
  * The literal `D:\` paths were removed from code, scripts and tests.
* `.env` support: `AppConfig.load()` reads `<project>/.env` (`KEY=VALUE`; real environment variables win). `.env.example` was updated. No new dependency.
* Dependencies: `pytz`, `python-dateutil` and `lxml` were added to `requirements.txt` and `pyproject.toml`. A **new** `requirements-lock.txt` records exact verified versions and the working interpreter (`C:\Users\PC\anaconda3\python.exe`).
* `pytest-cov` 7.1.0 was installed into the Anaconda environment (approved, U-6).

### A4 Point-in-time fix (FR-15, Auditability)
* `pit_aligner.py`:
  * **Date-only timestamps** (`YYYY-MM-DD`, or a naive midnight) are detected (`detect_timestamp_precision`) and map to the first session **strictly after** the publication date. The calendar date is taken as recorded and is not shifted through UTC→ET.
  * Dates outside the verified price calendar are projected with **NYSE holiday rules** (including Good Friday, Juneteenth from 2022, the Saturday New Year's rule, and the special closures 2018-12-05 and 2025-01-09) instead of a weekday-only rule.
  * A test confirms the rules reproduce the SPY trading calendar exactly for every weekday 2019-01-02 → 2026-11-20.
* `cleaner.py`:
  * Reads **all** Bronze versions per ticker. Prices: the latest snapshot wins per (ticker, date). SEC: the latest snapshot wins per accession. News: all snapshots are unioned and deduplicated.
  * Adds a `timestamp_precision` column to Silver news and SEC.
* **New** `scripts/run_silver.py`: a one-command, deterministic Silver rebuild.
* **Silver rebuilt** and diffed against the backup:

| Table | Rows (before → after) | Changes |
|---|---|---|
| silver_market_prices | 17,856 → 17,856 | none |
| silver_sec_filings | 206 → 206 | + `timestamp_precision` column; no values changed |
| silver_financial_news | 234 → 234 | + `timestamp_precision`; **68 archive rows** moved one session later (date-only fix). The other 19 archive rows were dated on weekends and were already Monday. |

* **Gold v1 was not modified.** Its `actionable_date` for those 68 rows is now known to be one session too early. Gold v1 is superseded by Gold v2 in Stage C and must not be used for signal work.

### A5 Tests
* New test files:
  * `test_pit_precision.py` (17 tests): date-only rule, precision detection, NYSE projection, rules-vs-SPY-calendar, Silver invariant.
  * `test_bronze_io_and_http.py` (8 tests): no-overwrite, version ordering, retry/backoff, cache, ledger.
  * `test_phase4r_pipeline.py` (7 tests): config windows, env overrides, SEC User-Agent requirement, coordinator kwargs and status, multi-version cleaner on fixtures.
* Hard-coded row counts (1,984 / 17,856 / 206 / 234) were replaced with invariants.
* Results: see the latest test run recorded in `PROJECT_STATUS.md`.

### Corrections to earlier audit statements
* "Mojibake in headlines" was **retracted**. It was a Windows console display artefact, and the stored text is correct Unicode.

---

## Blocked items awaiting the user
| Item | Needed |
|---|---|
| B1 SEC full ingestion (U-7) | `SEC_USER_AGENT` in `.env`, e.g. `SEC_USER_AGENT=AlphaEngine-Research your.name@university.edu` |
| B4 Reddit (U-3) | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` in `.env` (optional; FR-04 stays reported as unavailable otherwise) |

---

## Master completion instruction (2026-11-27): universe expansion, Gold v2, Phases 5–7

### Universe (decision U-1)
`scripts/build_universe.py` → `config/universe_2019_top30.csv`. It keeps the 8 development stocks and adds the 22 highest 2018 dollar-volume S&P 500 members as of 2019-01-01. The rule was fixed before any results. Details and survivorship disclosure: `docs/UNIVERSE_SELECTION.md`.
* `EntityMapper` loads the universe file, and the config uses `universe.mode: evaluation` (30 stocks).
* Multi-CIK support covers XOM and DIS. Aliases for FR-08 are in the universe file.
* Ingestion for the 30 stocks:
  * Prices: 31 symbols × 1,984 sessions.
  * SEC: 4,470 filings and 4,881 documents, with **0 failures** after one retried transient 504.
  * FNSPID re-extracted with 2019-symbol mapping.
  * The Ashraq re-query timed out (Hugging Face unreachable).
* Silver SEC extraction: MD&A found in 100% of 10-K/10-Q primaries for 26/30 companies. Gaps are WFC 0% (MD&A in an EX-13 "Financial Review"), PFE 84%, BRK-B 94% and T 97%. 10-K Risk Factors gaps are at C, INTC and GE (cross-reference layouts). All are recorded in `silver_sec_section_coverage`.

### Data-source investigations
* FNSPID NASDAQ file (23 GB, full articles to 2023-12): coverage was probed by range requests and the download was started. It stalled at 351 MB when the Hugging Face CDN became unreachable from this machine. **Not used** (it can't be checksum-verified, and the complete blocks are only early-alphabet tickers). Kept for a later resume.
* Financial PhraseBank: the published SHA-256 was recorded, but the ZIP (served only from the same CDN) is not downloadable yet.
* Stooq (delisted prices) sits behind a JavaScript bot check, which was not bypassed.

### Gold v2 (`sentiment/gold_v2.py`)
* INT8 dynamic quantisation was **rejected** after a benchmark (46% label agreement with fp32): `reports/benchmarks/finbert_precision_benchmark.json`.
* FinBERT fp32 is used on headlines (all), earnings press releases and MD&A, with ≤ 6 evenly spaced 510-token windows per document.
* LM covers every unit, including 10-K/10-Q full text, Risk Factors and 8-K text (those are LM-only, for CPU budget).
* The estimated FinBERT workload is ~10.8k windows ≈ 4.5 CPU-hours. The run is resumable with a per-text cache.

### Phases 5–7
* New packages: `signals/` (returns, events, analysis, pipeline), `backtesting/` (engine, pipeline), `reporting/report.py`.
* Scripts: `run_pipeline.py`, `vectorbt_crosscheck.py` (isolated conda env `alpha-vbt`), `build_completion_report.py`, `benchmark_finbert.py`.
* All signal and backtest parameters were pre-declared in `config/default.yaml` before any result existed.
