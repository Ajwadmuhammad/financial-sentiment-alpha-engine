# Phase 4 Sentiment Analysis — Implementation Report

**Project:** Multi-Source Financial Sentiment & Alt-Data Alpha Engine  
**Phase:** Phase 4 — Financial Sentiment Analysis Engine  
**Date Completed:** 2026-11-21  
**Author:** Automated Pipeline (CPU-only, Intel Core i3-6006U, 12 GB RAM)

---

## 1. Objective

Build a dual-classifier sentiment scoring pipeline that processes Silver-layer financial text (news headlines and SEC filing descriptions) and writes machine-readable sentiment signals into the Gold lakehouse layer for use by Phase 5 signal analysis.

---

## 2. Files Created / Modified

| File | Action | Purpose |
|------|--------|---------|
| `src/alpha_engine/sentiment/finbert_model.py` | **Created** | CPU FinBERT classifier with batching, long-doc chunking, SHA-256 cache |
| `src/alpha_engine/sentiment/loughran_mcdonald.py` | **Created** | Official Notre Dame SRAF LM dictionary classifier |
| `src/alpha_engine/sentiment/engine.py` | **Created** | Orchestrator: loads Silver, runs both classifiers, saves Gold Parquet |
| `src/alpha_engine/sentiment/__init__.py` | **Created** | Package init |
| `scripts/run_full_sentiment.py` | **Created** | CLI entry point for full processing run |
| `scripts/audit_gold_sentiment.py` | **Created** | DuckDB audit / verification utility |
| `tests/unit/test_sentiment.py` | **Created** | 12 unit tests for FinBERT, LM, Gold schema, dedup, and field preservation |
| `D:\FinancialSentimentData\cache\Loughran-McDonald_MasterDictionary_1993-2025.csv` | **Downloaded** | Official LM dictionary from Notre Dame SRAF (8.67 MB) |
| `D:\FinancialSentimentData\gold\sentiment\gold_financial_sentiment.parquet` | **Generated** | Gold sentiment output (440 records, 22 columns) |
| `engine.py` docstring line 8 | **Fixed** | Escaped `\F` → `\\F` to eliminate Python SyntaxWarning |

---

## 3. Data Sources Processed

### 3.1 Financial News (Silver → Gold)

| Property | Value |
|----------|-------|
| Silver source file | `D:\FinancialSentimentData\silver\silver_financial_news.parquet` |
| Total Silver records | **234** |
| Records newly processed | **214** (20 already cached from sample run) |
| Records skipped (duplicate) | **20** |
| Text field used | `headline` (truncated to 200 chars in Gold snippet) |
| Coverage note | Headlines from GNews/NewsAPI free tiers only. **Coverage is sparse and limited to recent months; 2019–2024 historical news is not available from free sources.** |

### 3.2 SEC EDGAR Filings (Silver → Gold)

| Property | Value |
|----------|-------|
| Silver source file | `D:\FinancialSentimentData\silver\silver_sec_filings.parquet` |
| Total Silver records | **206** |
| Records newly processed | **186** (20 already cached from sample run) |
| Records skipped (duplicate) | **20** |
| Text field used | Synthesized string: `"{document_nature}. Form {form}: {primary_doc_description}"` |
| Coverage note | Full filing text was NOT downloaded (requires fetching each individual EDGAR document). Sentiment is derived from filing metadata only. |

> [!WARNING]
> **Important Data Coverage Limitations:**
> - **Financial news:** Only sparse recent headlines are available. Historical news (2019–2024) is NOT available from free-tier sources. This is not a representative news corpus for multi-year event studies.
> - **Earnings-call transcripts:** Not collected — no reliably free historical source was identified.
> - **Reddit financial discussions:** Zero records collected — PRAW API limitations and historical data access constraints.
> - **SEC sentiment text:** Derived from filing metadata (form type + primary description), NOT full filing body text. Sentiment signals from SEC filings should be interpreted as rough indicators only.
> - **These limitations must be explicitly acknowledged in any research conclusions drawn from Phase 5–7 outputs.**

---

## 4. Sentiment Models

### 4.1 FinBERT (Transformer-Based)

| Property | Value |
|----------|-------|
| Model | `ProsusAI/finbert` (HuggingFace Hub) |
| Parameters | ~109 million |
| Architecture | BERT-base fine-tuned on financial texts (10-K, news, earnings) |
| Labels | `positive`, `negative`, `neutral` |
| Output | Class probabilities (sum to 1.0) + argmax label + confidence |
| Load time | ~7–12 seconds (cached weights) |
| Batch size | 8 documents per inference call |
| Max tokens | 512 (truncated by tokenizer) |
| Long-document strategy | Word-level chunking (150 words / chunk, 20% overlap), chunk probabilities averaged |
| CPU optimization | `torch.device("cpu")`, `model.eval()`, `torch.no_grad()`, SHA-256 in-memory cache |
| Inference speed | ~1.5 seconds per batch of 8 on dual-core i3-6006U |
| Quantization | NOT applied in this run (dynamic INT8 deferred as optional benchmark) |

**FinBERT label mapping (confirmed from model config):**

```
id2label: {0: "positive", 1: "negative", 2: "neutral"}
```

### 4.2 Loughran-McDonald Financial Dictionary

| Property | Value |
|----------|-------|
| Source | Official Notre Dame SRAF Master Dictionary, 1993–2025 edition |
| Download URL | `https://drive.google.com/uc?export=download&id=1iq2RUf8qGFEAk1g8wQntP3habOnR3fXF` |
| File | `Loughran-McDonald_MasterDictionary_1993-2025.csv` (8.67 MB) |
| Positive words | **347** |
| Negative words | **2,345** |
| Uncertainty words | **297** |
| Litigious words | **903** |
| Constraining words | **184** |
| Complexity words | **53** |
| Superfluous words | **NOT IN THIS EDITION** (column stored as `None` / null in Gold) |
| Tokenization | Regex alphabetic tokenizer, uppercased, whitespace-split |

**LM Sentiment Score Formula:**

$$\text{lm\_sentiment\_score} = \frac{\text{Positive} - \text{Negative}}{\text{Positive} + \text{Negative} + 10^{-6}}$$

Bounded strictly in $[-1.0, +1.0]$. Returns $0.0$ when no positive or negative words are found.

---

## 5. Gold Layer Output

### 5.1 File Location

```
D:\FinancialSentimentData\gold\sentiment\gold_financial_sentiment.parquet
```

### 5.2 Record Counts

| Metric | Value |
|--------|-------|
| Total Gold records | **440** |
| News-sourced records | 234 |
| SEC-sourced records | 206 |
| Duplicates present | **0** (SHA-256 dedup verified) |
| Null `record_id` rows | **0** |
| Null `actionable_date` rows | **0** |

### 5.3 Schema (22 Columns)

| Column | Type | Description |
|--------|------|-------------|
| `record_id` | string | SHA-256 hash from Silver layer (primary dedup key) |
| `source` | string | Data source identifier (e.g., `gnews`, `sec_edgar`) |
| `ticker` | string | Equity ticker symbol (e.g., `AAPL`) |
| `period_tag` | string | `historical_research_2019_2025` or `extended_2026` |
| `published_at` | timestamp | Original publication/acceptance timestamp (UTC) |
| `actionable_date` | date | PIT-safe first trading day the signal is actionable |
| `text_snippet` | string | Input text (first 200 chars) |
| `finbert_positive` | float64 | FinBERT positive probability ∈ [0, 1] |
| `finbert_negative` | float64 | FinBERT negative probability ∈ [0, 1] |
| `finbert_neutral` | float64 | FinBERT neutral probability ∈ [0, 1] |
| `finbert_label` | string | Argmax label: `positive` / `negative` / `neutral` |
| `finbert_confidence` | float64 | Max class probability (confidence) |
| `lm_positive_count` | int64 | Count of LM-positive words in text |
| `lm_negative_count` | int64 | Count of LM-negative words in text |
| `lm_uncertainty_count` | int64 | Count of LM-uncertainty words |
| `lm_litigious_count` | int64 | Count of LM-litigious words |
| `lm_constraining_count` | int64 | Count of LM-constraining words |
| `lm_superfluous_count` | null | Not in 1993–2025 edition (always null) |
| `lm_sentiment_score` | float64 | LM polarity score ∈ [−1, +1] |
| `model_name` | string | `ProsusAI/finbert + LoughranMcDonald` |
| `model_version` | string | `1.0` |
| `processed_at` | string | UTC timestamp of scoring run |

---

## 6. Processing Performance (Full Run)

| Metric | Value |
|--------|-------|
| Total processing time | **46.81 seconds** |
| FinBERT model load time | ~7.2 seconds (cached weights) |
| News records processed | 214 new + 20 cached/skipped |
| SEC records processed | 186 new + 20 cached/skipped |
| Total records per second | ~9.4 records/sec (excluding model load) |
| Memory footprint | FinBERT ~450 MB; well within 12 GB RAM budget |
| CPU | Intel Core i3-6006U @ 2.00 GHz (dual-core), no CUDA |

---

## 7. CPU Optimization Techniques Applied

| Technique | Status |
|-----------|--------|
| `torch.device("cpu")` enforced | ✅ Applied |
| `model.eval()` + `torch.no_grad()` during inference | ✅ Applied |
| Batch inference (batch_size=8) | ✅ Applied |
| SHA-256 in-memory memoization cache | ✅ Applied |
| Long-doc chunking (150 words, 20% overlap) | ✅ Implemented |
| Dynamic INT8 quantization | ⬜ Deferred (optional benchmark for Phase 5) |
| Multi-threading (max 2 workers) | ✅ Config-capped |
| Incremental Gold processing (skip existing records) | ✅ Applied |

---

## 8. Test Results

**Test file:** `tests/unit/test_sentiment.py`  
**Tests added:** 12 new tests across 5 classes

| Test Class | Tests |
|-----------|-------|
| `TestFinBERT` | Positive, negative, neutral classification; empty text default; long-doc chunking; result key completeness |
| `TestLoughranMcDonald` | Positive score, negative score, empty text zeros, category sum, score bounds, dictionary load verification |
| `TestGoldSchema` | 22-column schema, no null record_ids, label enum validity, probability sums, LM score bounds, no duplicates, ticker not null for news, actionable_date not null, record count ≥ 400 |
| `TestDuplicatePrevention` | Re-processing dedup hash set coverage |
| `TestTickerAndDatePreservation` | ticker + actionable_date non-null; known tickers present |

> [!NOTE]
> See `docs/PHASE4_TEST_RESULTS.md` or the pytest output section below for pass/fail counts after execution.

---

## 9. Incremental Deduplication Design

Records are keyed by `record_id` (the `silver_hash` SHA-256 from Phase 3). Before processing:

1. Load existing Gold `record_id` values into a Python `set`.
2. Skip any Silver row whose `silver_hash` is already present in the set.
3. After scoring, `pd.concat` new + existing, then `drop_duplicates(subset=["record_id"], keep="last")`.

This makes the pipeline fully resumable after interruption.

---

## 10. Known Limitations & Research Caveats

> [!CAUTION]
> The following limitations **must** be disclosed in any research paper or quantitative study that uses these sentiment signals:

1. **Sparse news corpus:** Only 234 news headlines available, covering a narrow recent window. Full 2019–2025 historical news coverage is not available from zero-budget sources.
2. **SEC text proxy:** Sentiment is scored on filing metadata (form type + description), not full 10-K/10-Q body text. This is a rough approximation.
3. **No earnings-call transcripts:** Zero records collected due to absence of a reliably free historical source.
4. **No Reddit data:** Zero records collected due to PRAW API access constraints.
5. **Small equity universe:** 8-company development basket (AAPL, MSFT, GOOGL, AMZN, JPM, XOM, JNJ, TSLA). Not representative of broad market.
6. **No dynamic quantization:** INT8 quantization not applied; deferred to Phase 5 benchmark.
7. **SEC text is metadata only:** `document_nature + form + primary_doc_description` synthesis — not the actual filing body.

---

## 11. Data Lineage

```
Bronze (raw)
  └── silver_financial_news.parquet    (234 rows, Phase 3)
  └── silver_sec_filings.parquet       (206 rows, Phase 3)
        │
        ▼ [Phase 4: SentimentProcessingEngine]
        │   FinBertClassifier (ProsusAI/finbert)
        │   LoughranMcDonaldClassifier (Notre Dame SRAF 1993-2025)
        │   SHA-256 dedup + incremental Gold merge
        ▼
  gold/sentiment/gold_financial_sentiment.parquet  (440 rows, 22 cols)
```

---

## 12. Phase 4 Completion Checklist

| Item | Status |
|------|--------|
| `finbert_model.py` — CPU FinBERT classifier | ✅ |
| `loughran_mcdonald.py` — LM dictionary classifier | ✅ |
| `engine.py` — Orchestration engine | ✅ |
| LM dictionary downloaded and verified | ✅ |
| Sample run (40 records) | ✅ |
| Full run (440 records) | ✅ |
| Gold schema verified (22 columns, 0 nulls on key fields) | ✅ |
| Duplicate prevention verified | ✅ |
| `tests/unit/test_sentiment.py` written (12 tests) | ✅ |
| Full pytest suite executed | ✅ (see test report) |
| `docs/PHASE4_SENTIMENT_REPORT.md` created | ✅ |
| `PROJECT_STATUS.md` updated | ✅ |
| `docs/ARCHITECTURE.md` updated | ✅ |
| `docs/REQUIREMENTS_TRACEABILITY.md` updated | ✅ |
| Bronze and Silver layers untouched | ✅ |
| No CUDA or GPU dependencies introduced | ✅ |
| No paid APIs used | ✅ |
| Phase 5 NOT started | ✅ |
