# Multi-Source Financial Sentiment & Alt-Data Alpha Engine

Does the tone of financial news and SEC filings predict subsequent stock returns? This Python project tests that question on 30 U.S. large-cap stocks, with SPY as a benchmark. It builds point-in-time sentiment signals, runs event studies, and simulates a cost-aware long/short portfolio. It is designed for historical research on a CPU.

**Result.** The primary strategy earned a net Sharpe of **+0.12** out of sample and **+0.85** in the 2026 holdout. Its factor-adjusted alpha was statistically inconclusive in both periods, and the walk-forward strategy had negative net Sharpe. The study found no reliable evidence of alpha for the tested strategy. [Full research report](reports/FINAL_RESEARCH_REPORT.md) · [Backtest table](reports/tables/backtest_summary.csv)

## Architecture

| Stage | What it does |
| --- | --- |
| **Bronze** | Saves append-only snapshots of adjusted market prices, SEC filings and exhibits, news, and daily Fama–French factors plus momentum. The study also uses separately acquired historical news archives. |
| **Silver** | Cleans and deduplicates records, validates company links, extracts filing sections, and assigns each event its first actionable trading session. Data is stored in Parquet. |
| **Gold** | Scores eligible text with [FinBERT](https://huggingface.co/ProsusAI/finbert) and the Loughran–McDonald dictionary. Caches sentiment results by text hash and records scorer metadata and output checksums. |
| **Signals and backtest** | Standardizes scores using earlier dates, builds a daily ticker panel with time decay, and measures 1-, 3-, 5-, and 10-session abnormal returns and rank correlations. The pandas engine simulates long/short portfolios with turnover costs and short borrow. |
| **Reporting** | Produces research tables, plots, and a run manifest. The read-only Streamlit dashboard queries local Parquet with DuckDB. |

For a precisely timestamped event, the same session is eligible only if it was published **before 09:30 U.S. Eastern time** on a trading day. All other precise timestamps and date-only records advance to the next eligible session. The portfolio forms positions at the actionable session’s close and earns returns starting the following session. [Technical documentation](docs/TECHNICAL_DOCUMENTATION.md) · [Research configuration](config/default.yaml)

## Set up from a fresh clone

The saved report, plots, and aggregate tables can be read on GitHub without installing anything. For a local run, use Python 3.13, the reference version, and a writable data directory outside the checkout. The examples use PowerShell. CUDA is unnecessary.

### 1. Install dependencies and configure storage

```powershell
git clone https://github.com/Ajwadmuhammad/financial-sentiment-alpha-engine.git
cd financial-sentiment-alpha-engine

python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install torch --index-url https://download.pytorch.org/whl/cpu
& $py -m pip install -e ".[dev]" statsmodels matplotlib tzdata

$env:DATA_ROOT = Join-Path (Split-Path -Parent (Get-Location).Path) "financial-sentiment-data"
Copy-Item .env.example .env
```

Edit your local `.env` and give `SEC_USER_AGENT` a project name and a real contact email for EDGAR requests. Set `FINNHUB_API_KEY` only if you plan to collect Finnhub news. The PowerShell example sets `DATA_ROOT` for the current shell. To reuse the path in new terminals, put the absolute path in your local `.env`. The `.env` file, downloaded data, and model cache stay local. [Environment template](.env.example) · [Reference package versions](requirements-lock.txt) · [PyTorch installation options](https://pytorch.org/get-started/locally/)

You can verify local configuration and storage support before downloading data.

```powershell
& $py -m pytest tests/unit/test_config.py tests/unit/test_storage_foundation.py
```

### 2. Build your own lakehouse

Download `Loughran-McDonald_MasterDictionary_1993-2025.csv` from Notre Dame and place it in the `cache` subdirectory of `DATA_ROOT`. Use the exact filename. The first Gold run downloads FinBERT from Hugging Face if it is absent from the local model cache. [Official dictionary download](https://sraf.nd.edu/loughranmcdonald-master-dictionary/) · [FinBERT model and terms](https://huggingface.co/ProsusAI/finbert)

```powershell
New-Item -ItemType Directory -Force (Join-Path $env:DATA_ROOT "cache") | Out-Null

# After placing the dictionary in cache, fetch market data, SEC text, news, and factors.
& $py scripts/run_ingestion.py --sources prices sec news factors
```

Check the printed source status before proceeding. Gold needs SEC document text and clean news inputs, and the downstream analysis needs prices and daily factors. A full-history download and CPU sentiment run can take hours. Vendor availability and rate limits affect coverage.

The default ingestion covers Yahoo Finance prices, SEC filings, Yahoo RSS, the Ashraq headline archive, and Kenneth French factors. The published study also used FNSPID and a Finnhub backfill. If you have access under the source terms, import FNSPID with `scripts/extract_fnspid.py <local-csv> --date-only` and run `scripts/backfill_finnhub.py` with your own key **before** building Silver. A new download can produce different results because vendor data changes and some historical coverage cannot be reconstructed. The published manifest records the files used for the saved run. [Source coverage and usage terms](docs/SOURCE_DECISION_LOG.md) · [Published run manifest](reports/run_manifest.json)

```powershell
& $py scripts/run_pipeline.py --stages silver gold
# After the Gold manifest reports "complete": true:
& $py scripts/run_pipeline.py --stages signals backtest report
```

The final command regenerates local research tables, figures, and the report under `reports/`.

### 3. Open the dashboard

```powershell
& $py -m pip install -r requirements-dashboard.txt
& $py -m streamlit run dashboard/app.py
```

Open the local address printed by Streamlit. The dashboard reads the lakehouse built in step 2. [Dashboard guide](docs/DASHBOARD.md)

## What the backtest found

The primary strategy, `combined_h5`, rebalances every five trading sessions. It goes long the highest-scoring third and short the lowest-scoring third, with 50% of portfolio value on each side at rebalance. Net returns include **6 basis points per dollar traded** and **50 basis points per year on short notional**.

| Evaluation period | Net Sharpe | Four-factor alpha t-statistic |
| --- | ---: | ---: |
| In-sample, 2019–2022 | −0.82 | −1.65 |
| Out-of-sample, 2023–2025 | +0.12 | +0.52 |
| Holdout, Jan 1–Nov 21, 2026 | +0.85 | +0.97 |

The five-session rank correlation between the combined signal and subsequent abnormal returns was near zero out of sample (`+0.0001`). The separate walk-forward strategy posted net Sharpe of **−0.22** in 2020–2025 and **−0.34** in the 2026 holdout. The holdout’s factor regression covered 187 of its 224 strategy sessions because the factor data ended September 30. [Signal results](reports/tables/panel_ic.csv) · [Backtest results](reports/tables/backtest_summary.csv)

The main limitations are uneven news coverage, a small stock universe with missing historical records for some delisted constituents, and simplified execution costs. Reddit and earnings-call transcripts were unavailable for the study. SEC 8-K Item 2.02 earnings press releases are tracked as a labelled proxy for earnings-related text. [Data coverage](docs/DATA_COVERAGE.md) · [Universe selection](docs/UNIVERSE_SELECTION.md) · [Full methodology and limitations](reports/FINAL_RESEARCH_REPORT.md)
