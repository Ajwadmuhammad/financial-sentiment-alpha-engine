# System Architecture & Engineering Blueprint

## 1. System Overview

The **Multi-Source Financial Sentiment & Alt-Data Alpha Engine** is an institutional-grade quantitative research framework designed to evaluate the statistical and economic relationship between multi-source alternative textual sentiment and abnormal stock returns.

```
[ Sources: SEC EDGAR | Earnings Calls | Financial News | Reddit | Market Prices ]
                                   │
                                   ▼
          [ Bronze Storage: Raw JSON/HTML/Parquet with Ingest Metadata ]
                                   │
                                   ▼
    [ Silver Storage: Normalized Timestamps, Cleaned Text, PIT Ticker/CIK Mapping ]
                                   │
                                   ▼
      [ Sentiment Scoring: FinBERT (CPU Quantized/Batched) & Loughran-McDonald ]
                                   │  (SHA-256 Memoized Cache)
                                   ▼
           [ Gold Storage: DuckDB Feature Store & Aligned Forward Returns ]
                                   │
                                   ▼
       [ Alpha Research: Sentiment Deltas, Information Coefficient (IC) Analysis ]
                                   │
                                   ▼
    [ Backtesting: VectorBT Quantile Portfolios, Long/Short Strategies, Friction ]
                                   │
                                   ▼
         [ Reporting: Walk-Forward Validation, Tearsheets, Risk Metrics ]
```

---

## 2. Hardware-Conscious CPU Optimization

- **Host Specifications:** Dual-core Intel Core i3-6006U @ 2.00 GHz, 12GB RAM, Windows 10.
- **Pure CPU Policy:** No CUDA or GPU runtime requirements.
- **Inference Optimization:**
  - Dynamic INT8 quantization (`torch.quantization.quantize_dynamic`) available as a benchmarked optimization.
  - Batched scoring (batches of 8–16 documents).
  - Cryptographic content-hash caching (SHA-256): Identical filings or news items are never scored more than once.
- **Memory Safety:** Streaming out-of-core Parquet serialization; worker threads capped at 2.

---

## 3. Data Lakehouse Architecture (DuckDB + Parquet)

1. **Bronze Layer (`D:\FinancialSentimentData\bronze`):**
   - Immutable raw data preserving exact publication timestamps, headers, and source attribution.
2. **Silver Layer (`D:\FinancialSentimentData\silver`):**
   - Text cleaning, boiler-plate stripping, exact deduplication, entity-to-ticker mapping.
3. **Gold Layer (`D:\FinancialSentimentData\gold`):**
   - Point-in-time aligned features, sentiment scores, sentiment momentum/deltas, and forward abnormal returns ($T \in \{1, 3, 5, 10\}$ days).
4. **Cache Layer (`D:\FinancialSentimentData\cache`):**
   - Parquet-backed sentiment cache and temporary query artifacts.

---

## 4. Initial Development Universe vs. Production Universe

- **Initial Development Basket (8 Equities):**
  - `AAPL`, `MSFT`, `NVDA`, `JPM`, `AMZN`, `XOM`, `JNJ`, `TSLA`
  - High liquidity, wide sector representation, extensive news/filing coverage for fast pipeline verification.
- **Production Universe (Deferred to Phase 7):**
  - Expanded S&P 100/500 historical universe with point-in-time index constituent modeling to account for survivorship bias.
