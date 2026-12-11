# Point-in-Time (PIT) Alignment Specification & Audit Report

**Project:** Multi-Source Financial Sentiment & Alt-Data Alpha Engine  
**Module:** `src.alpha_engine.engineering.pit_aligner.py`  
**Date of Audit:** 2026-11-21  

---

## 1. Review of Prior Logic & Look-Ahead Bias Identification

In daily rebalanced quantitative strategies where portfolio positioning occurs at **Market Open (09:30:00 US/Eastern)** or evaluates full-day close-to-close returns, assigning same-day actionability to events published between 09:30 and 16:00 introduces **look-ahead bias**:
- **The Defect:** If a news headline or SEC filing is released at `14:00:00 Eastern` on trading day $D$, a daily strategy executing at `09:30:00 Eastern` on day $D$ could not have observed that information. If day $D$'s entire daily return is attributed to that signal, future information from the afternoon is retroactively credited to the morning open.
- **The Correction:** Information published **during market hours** ($\ge 09:30:00$ Eastern) or **after market close** must be shifted to the **next trading session ($D+1$)**.

---

## 2. Conservative Daily Execution Convention Implemented

The Point-in-Time engine ([pit_aligner.py](file:///D:/FinancialSentimentProject/src/alpha_engine/engineering/pit_aligner.py)) now strictly enforces the following convention:

| Event Publication Timing (America/New_York) | Actionable Trading Session | Execution Rationale |
| :--- | :--- | :--- |
| **Strictly Before Market Open** ($< 09:30:00$ on Trading Day $D$) | **Day $D$** | Information is fully disseminated prior to the opening bell; actionable for day $D$'s session. |
| **Exactly at Market Open** ($= 09:30:00$ on Trading Day $D$) | **Day $D+1$** (Next trading day) | Cannot guarantee order generation and exchange intake at the exact opening second. |
| **During Market Hours** ($09:30:01$ to $15:59:59$ on Trading Day $D$) | **Day $D+1$** (Next trading day) | Intraday news cannot be traded retroactively at day $D$'s opening bell. |
| **At or After Market Close** ($\ge 16:00:00$ on Trading Day $D$) | **Day $D+1$** (Next trading day) | Regular trading session is closed; actionable at next day's open. |
| **Friday After Close** ($\ge 16:00:00$ Friday) | **Monday** (Next trading day) | Actionable on the next active trading session. |
| **Weekends & Exchange Holidays** (Saturday, Sunday, Thanksgiving, etc.) | **Next Active Trading Day** | Actionable on the next session appearing in the verified exchange calendar. |
| **Missing or Ambiguous Timestamps** | `None` / Rejected | Conservatively dropped; never artificially assigned an early date. |

---

## 3. Timestamp Normalization & Calendar Verification

1. **Storage Normalization:** All original timestamps are normalized and stored as UTC strings (`YYYY-MM-DD HH:MM:SS UTC`). The raw source timestamp strings are preserved alongside them.
2. **Daylight Saving (EST / EDT) Awareness:** Converted dynamically using `America/New_York` (`pytz`), correctly switching between UTC-4 (EDT) in summer and UTC-5 (EST) in winter without clock-shift errors.
3. **Verified Exchange Calendar:** The engine checks against the 1,984 active trading sessions of the SPY benchmark (2019-01-02 to 2026-11-20), accurately skipping holidays like Thanksgiving, Good Friday, Independence Day, Christmas, and weekends.

---

## 4. Historical Integrity & Silver Recalculation Impact

- **Bronze Immutability:** 100% preserved. Zero Bronze files were modified or deleted.
- **Affected Records in Silver:**
  - **SEC Filings:** 114 filings published during market hours ($\ge 09:30$ Eastern) were conservatively shifted from day $D$ to day $D+1$. All 206 filings in `silver_sec_filings.parquet` now carry strictly look-ahead-free actionable trading dates.
  - **Financial News:** 120 news items published after 09:30 Eastern were shifted to their correct next trading session ($D+1$), including live weekend news from 2026-11-21 which maps to Monday 2026-11-23.
  - **Market Prices:** 17,856 daily sessions remained identical, maintaining strict date partition tags (`historical_research_2019_2025` vs `extended_2026`).

---

## 5. Comprehensive Edge-Case Test Suite

23 unit tests pass cleanly in `pytest tests/ -v`, including dedicated edge cases in [test_silver_engineering.py](file:///D:/FinancialSentimentProject/tests/unit/test_silver_engineering.py):
1. `test_pit_strictly_before_market_open` (08:00 Eastern $\rightarrow$ Day $D$)
2. `test_pit_exactly_at_market_open` (09:30:00 Eastern $\rightarrow$ Day $D+1$)
3. `test_pit_during_market_hours` (11:45 Eastern $\rightarrow$ Day $D+1$)
4. `test_pit_exactly_at_market_close` (16:00:00 Eastern $\rightarrow$ Day $D+1$)
5. `test_pit_after_market_close` (18:30 Eastern $\rightarrow$ Day $D+1$)
6. `test_pit_friday_after_market_close` (Friday 17:00 Eastern $\rightarrow$ Monday)
7. `test_pit_saturday_and_sunday` (Saturday & Sunday $\rightarrow$ Monday)
8. `test_pit_exchange_holiday` (Day before Thanksgiving $\rightarrow$ Black Friday, skipping holiday)
9. `test_pit_daylight_saving_transitions` (EDT UTC-4 and EST UTC-5 verification)
10. `test_pit_missing_or_ambiguous_timestamps` (Returns `None`)
11. `test_bronze_immutability` (Confirms Bronze files remain untouched)
12. `test_silver_parquet_tables_validity` (Confirms 0 missing actionable dates across all 206 filings and 234 news records)
