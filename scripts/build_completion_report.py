"""Build FINAL_PROJECT_COMPLETION_REPORT.md: every SRS requirement -> implementation, files, test
evidence, status, limitations. Test counts / coverage come from the latest pytest run
(reports/tests/junit.xml, reports/tests/coverage.json); outcome-dependent statuses are computed
from artifacts on disk, so the report cannot claim what does not exist.

Usage:
    python -m pytest tests --junitxml=reports/tests/junit.xml --cov=alpha_engine --cov-report=json:reports/tests/coverage.json
    python scripts/build_completion_report.py
"""

import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from alpha_engine.config.settings import AppConfig  # noqa: E402

C, P, B, A = "COMPLETE", "PARTIAL", "BLOCKED", "ALTERNATIVE"


def exists(rel: str) -> bool:
    return (ROOT / rel).exists()


def main():
    cfg = AppConfig.load()
    D = cfg.storage.data_root
    gold = D / "gold"
    tests_xml = ROOT / "reports" / "tests" / "junit.xml"
    cov_json = ROOT / "reports" / "tests" / "coverage.json"
    t = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "time": 0.0}
    per_file = {}
    if tests_xml.exists():
        root = ET.parse(tests_xml).getroot()
        suites = [root] if root.tag == "testsuite" else list(root)
        for s in suites:
            for k in ("tests", "failures", "errors", "skipped"):
                t[k] += int(s.get(k, 0))
            t["time"] += float(s.get("time", 0))
            for tc in s.iter("testcase"):
                f = tc.get("classname", "").split(".")[2] if tc.get("classname", "").count(".") >= 2 else tc.get("classname", "")
                per_file[f] = per_file.get(f, 0) + 1
    cov = json.loads(cov_json.read_text())["totals"]["percent_covered"] if cov_json.exists() else None

    gman = json.loads((gold / "sentiment" / "gold_sentiment_v2_manifest.json").read_text()) \
        if (gold / "sentiment" / "gold_sentiment_v2_manifest.json").exists() else {}
    pb = ROOT / "reports" / "tables" / "model_evaluation_phrasebank.json"
    pb_ok = pb.exists() and json.loads(pb.read_text()).get("subsets")
    vbt = ROOT / "reports" / "tables" / "vectorbt_crosscheck.json"
    vbt_ok = vbt.exists()
    reddit_files = list((D / "bronze" / "reddit").glob("*_reddit*.json")) if (D / "bronze" / "reddit").exists() else []
    gold_ok = bool(gman.get("complete"))

    def tf(*names):
        return ", ".join(f"`tests/unit/{n}`" for n in names)

    R = [
        # id, requirement, implementation, files, tests, status, limitation
        ("FR-01", "Collect 10-K, 10-Q, relevant 8-K with timestamps", "Full submissions history (all pages, multi-CIK), all 10-K/10-Q/8-K 2019-2026, 8-K items -> relevance, documents + EX-99.1/EX-13, acceptance timestamps", "`ingestion/sec_documents.py`, `scripts/run_sec_documents.py`", tf("test_stage_b.py"), C, "None for the 30-stock universe (one transient 504 retried successfully)."),
        ("FR-02", "Ingest earnings-call transcripts with call date/time", "Not ingested. Labelled proxy: 8-K Item 2.02 EX-99.1 earnings press releases (never counted as transcripts). Candidate sources evaluated in `docs/SOURCE_DECISION_LOG.md`", "`ingestion/sec_documents.py`, `engineering/sec_silver.py`", tf("test_stage_b.py"), B, "No transcript source with confirmed licence terms; the best free corpus has Capital IQ provenance. Owner/supervisor licence decision required."),
        ("FR-03", "Financial-news headlines + timestamps", "Yahoo RSS (live) + Finnhub company news (2025-12 onward, daily) + Ashraq archive + FNSPID All_external and NASDAQ files (CC BY-NC 4.0, checksum-verified, date-only); FR-08 validation; cross-source dedup preferring precise timestamps", "`ingestion/financial_news.py`, `ingestion/finnhub_news.py`, `scripts/extract_fnspid.py`, `engineering/cleaner.py`", tf("test_phase4r_pipeline.py", "test_stage_b.py", "test_finnhub_news.py"), P, "No free news for 2024-01..2025-11 (all tickers); 11 tickers have no news 2021-2023 in FNSPID; Finnhub caps ~250 items/day (NVDA truncated on 81 days)."),
        ("FR-04", "Posts/comments from finance communities", "OAuth connector (posts; author not stored); coordinator reports 'unavailable' without credentials", "`ingestion/reddit_discourse.py`, `ingestion/coordinator.py`", tf("test_ingestion.py", "test_phase4r_pipeline.py"), C if reddit_files else B, "No Reddit API credentials yet: Reddit requires approval before an app can be created; a researcher access request was submitted 2026-11-28 and is pending. The official API has no 2019-2025 history. Comments not implemented." if not reddit_files else ""),
        ("FR-05", "Daily adjusted prices, benchmark, factor series", "yfinance adj OHLCV for 30 stocks + SPY (1,984 sessions each); Fama-French 3F + momentum daily", "`ingestion/market_prices.py`, `ingestion/factors.py`", tf("test_ingestion.py", "test_stage_b.py", "test_pit_precision.py"), C, "Delisted 2019 constituents have no free prices (survivorship disclosed); FF data ends 2026-09-30."),
        ("FR-06", "Cache raw responses, record failures, resume", "Append-only Bronze snapshots; ledgered HTTP client (JSONL ledger, gzip cache, retry/backoff, failed_requests); resumable document, extraction and sentiment caches", "`utils/http_client.py`, `utils/bronze_io.py`", tf("test_bronze_io_and_http.py"), C, ""),
        ("FR-07", "Remove markup/boilerplate/duplicates, keep raw", "HTML->text (hidden XBRL, numeric tables, running headers removed); per-ticker and cross-source dedup; raw kept write-once + backups", "`engineering/sec_text.py`, `engineering/cleaner.py`", tf("test_stage_b.py", "test_phase4r_pipeline.py"), C, ""),
        ("FR-08", "Validated ticker linking; exclude ambiguous", "Alias-based link validation: validated / ambiguous (roundups, multi-company) / unrelated; only validated feed signals; multi-ticker story flags", "`engineering/relevance.py`, `config/universe_2019_top30.csv`", tf("test_stage_b.py"), C, "Conservative aliases miss some genuine headlines (e.g. bare 'Visa')."),
        ("FR-09", "Store source, ticker, UTC ts, id/hash, cleaned text", "Silver news + SEC documents tables with all fields, raw SHA-256 and Bronze path", "`engineering/cleaner.py`, `engineering/sec_silver.py`", tf("test_phase4r_pipeline.py"), C, ""),
        ("FR-10", "Chunk long docs; aggregate chunk scores", "510-token windows, token-weighted mean; systematic sample of <= 6 windows per document (CPU budget)", "`sentiment/gold_v2.py`", tf("test_gold_v2_eval.py"), C, "Documents longer than 6 windows are scored on an evenly spaced sample (recorded per row)."),
        ("FR-11", "FinBERT pos/neg/neu + net sentiment", "Gold v2 finbert_* probabilities, finbert_net, label, model revision/precision provenance", "`sentiment/gold_v2.py`", tf("test_gold_v2_eval.py", "test_sentiment.py"), C if gold_ok else P, "" if gold_ok else "Gold v2 scoring incomplete (see manifest)."),
        ("FR-12", "LM tone + uncertainty benchmark", "LM counts, % of words, tone (NaN without polarity words), uncertainty/litigious/constraining/complexity", "`sentiment/gold_v2.py`, `sentiment/loughran_mcdonald.py`", tf("test_gold_v2_eval.py", "test_sentiment.py"), C, ""),
        ("FR-13", "Optional embedding/LLM scorer", "MiniLM embeddings + logistic regression, cross-validated on PhraseBank", "`sentiment/evaluation.py`", tf("test_gold_v2_eval.py"), C if pb_ok else B, "" if pb_ok else "Depends on the PhraseBank file (HF CDN unreachable); code implemented and unit-tested."),
        ("FR-14", "Evaluate model on labelled sample", "FinBERT / LM / embedding on PhraseBank AllAgree + 50Agree with training-overlap disclosure", "`sentiment/evaluation.py`", tf("test_gold_v2_eval.py"), C if pb_ok else B, "" if pb_ok else "PhraseBank ZIP not downloadable (HF CDN unreachable); SHA-256 recorded for verification once available."),
        ("FR-15", "Map events to first eligible trading period", "09:30 ET rule, date-only -> next session, NYSE calendar, z-scores from strictly earlier events, entry at close of actionable day", "`engineering/pit_aligner.py`, `signals/events.py`, `backtesting/engine.py`", tf("test_silver_engineering.py", "test_pit_precision.py", "test_signals_backtest.py"), C, ""),
        ("FR-16", "Abnormal returns (market / factor model), 1/3/5/10d", "Market-model and FF4 CARs, tradable + reaction windows, estimation [-250,-11]", "`signals/returns.py`", tf("test_signals_backtest.py"), C, "No intraday prices: tradable window starts at the close of the actionable day."),
        ("FR-17", "Rank IC, quantile returns, regressions with uncertainty", "Daily Spearman IC (Newey-West), tercile spreads, event regressions (date-clustered SEs)", "`signals/analysis.py`", tf("test_analysis_repro.py"), C, "30-stock cross-section is small."),
        ("FR-18", "Sources separately and combined; incremental contribution", "Per-source event studies and panels; news-vs-SEC joint regressions", "`signals/analysis.py`, `signals/events.py`", tf("test_analysis_repro.py"), P, "Transcripts and Reddit cannot be evaluated (no data); news overlaps SEC in 2019-2023 (uneven by ticker) and from 2025-12; no news in 2024-01..2025-11."),
        ("FR-19", "Long top / short bottom portfolio", "Dollar-neutral tercile long/short", "`backtesting/engine.py`", tf("test_signals_backtest.py"), C, ""),
        ("FR-20", "Configurable holding, rebalancing, construction", "holding_days, quantile, gross exposure, min names (config)", "`backtesting/engine.py`, `config/default.yaml`", tf("test_signals_backtest.py"), C, ""),
        ("FR-21", "Commissions, slippage, borrow costs", "Turnover-based commission + slippage; daily borrow on shorts; cost sensitivity", "`backtesting/engine.py`, `backtesting/pipeline.py`", tf("test_signals_backtest.py"), C, "No market-impact model."),
        ("FR-22", "Ann. return, Sharpe, MDD, turnover, hit rate, gross and net", "performance(), gross and net per split, vs SPY; FF4 alpha", "`backtesting/engine.py`", tf("test_signals_backtest.py"), C, ""),
        ("FR-23", "Out-of-sample / walk-forward with pre-defined splits", "Pre-registered IS 2019-22 / OOS 2023-25 / 2026 holdout; expanding yearly walk-forward", "`config/default.yaml`, `backtesting/engine.py`", tf("test_signals_backtest.py"), C, ""),
        ("FR-24", "Report: coverage, sentiment, event study, backtest", "Generated report + figures from pipeline outputs; coverage report", "`reporting/report.py`, `scripts/audit_coverage.py`", tf("test_analysis_repro.py"), C if exists("reports/FINAL_RESEARCH_REPORT.md") else P, ""),
        ("FR-25", "Reproduce from raw data + config + seed via one command", "`scripts/run_pipeline.py`; seeds; deterministic stages; run manifest with checksums", "`scripts/run_pipeline.py`, `reporting/report.py`", tf("test_analysis_repro.py", "test_phase4r_pipeline.py"), C if exists("reports/run_manifest.json") else P, "Ingestion from live sources is not bit-reproducible (vendors revise data); everything downstream of stored Bronze is."),
        ("NFR-01", "~500 MB text in 4 h (target)", "Measured: FinBERT fp32 ~1.4-1.8 s per 510-token window; INT8 rejected; LM on all text, FinBERT on sampled windows", "`scripts/benchmark_finbert.py`", "-", A, "Target not achievable for FinBERT on an i3-6006U (below the 16 GB reference); documented."),
        ("NFR-02", "Common queries <= 10 s", "DuckDB/Parquet; large text in separate tables", "`scripts/audit_*.py`", "-", C, "Not formally benchmarked beyond the pipeline's own query times."),
        ("NFR-03", "Credentials outside code", "`.env` loader; SEC_USER_AGENT and Reddit keys only from env", "`config/settings.py`", tf("test_phase4r_pipeline.py"), C, ""),
        ("NFR-04", "Minimise social-media personal data", "Reddit connector stores no author identifiers", "`ingestion/reddit_discourse.py`", "-", C, "No Reddit data collected."),
        ("NFR-05", "No brokerage / live orders", "None present", "-", "-", C, ""),
        ("QA-Reproducibility", "Same inputs/config/seed -> same outputs", "Deterministic Silver/Gold/signals/backtest; checksums; manifest", "`reporting/report.py`", tf("test_analysis_repro.py"), C, ""),
        ("QA-Auditability", "Tests verify no use of unavailable observations", "PIT, date-only, z-score, CAR window and backtest timing tests", "-", tf("test_pit_precision.py", "test_signals_backtest.py"), C, ""),
        ("QA-Modularity", "Replaceable connectors/models/backtester", "Separate modules per connector, scorer, engine; VectorBT cross-check uses the same weights", "`src/alpha_engine/*`", "-", C, "No formal abstract base classes."),
        ("QA-Testability", "Automated tests; 70% coverage target", f"{t['tests']} tests; coverage {cov:.1f}%" if cov else "see test run", "`tests/unit/*`", "all", C if (cov or 0) >= 70 and t["failures"] == 0 and t["errors"] == 0 else P, ""),
        ("QA-Portability", "Windows/Linux/macOS", "No hard-coded drive paths in code; paths from config/env", "`config/settings.py`", tf("test_phase4r_pipeline.py"), P, "Only exercised on Windows; config default data_root is a Windows path (override via DATA_ROOT)."),
        ("Backtest library (SRS 3.3)", "Backtrader or VectorBT", "pandas engine primary; VectorBT cross-check in an isolated conda env", "`backtesting/engine.py`, `scripts/vectorbt_crosscheck.py`", "-", A if vbt_ok else P, "VectorBT cannot run in the main env (numba vs NumPy 2.4)." + ("" if vbt_ok else " Cross-check not completed.")),
        ("Universe (SRS 2.6)", "S&P 500 working universe, membership fixed", "30-stock rule-based subset of 2019-01-01 membership (decision U-1)", "`scripts/build_universe.py`, `docs/UNIVERSE_SELECTION.md`", "-", A, "Subset, not the full S&P 500; delisted constituents unavailable; TSLA not a 2019 member."),
        ("Notebooks (SRS 3.1)", "Exploratory notebooks", "`notebooks/01_explore_gold_v2.ipynb` (executed)", "`notebooks/`", "-", C if exists("notebooks/01_explore_gold_v2.ipynb") else P, ""),
        ("AC-1", "Run ingests sources or reports unavailable with reasons", "Coordinator source_status for every source", "`ingestion/coordinator.py`", tf("test_phase4r_pipeline.py"), C, ""),
        ("AC-2", "Every event has source, security id, PIT timestamp", "Gold v2 / events carry ticker, source, published_at_utc, actionable date, precision", "`sentiment/gold_v2.py`", tf("test_pit_precision.py"), C, ""),
        ("AC-3", "Scores traceable to document and model", "unit_id/document_ref/raw SHA-256 + model revision, precision, dictionary SHA-256", "`sentiment/gold_v2.py`", tf("test_gold_v2_eval.py"), C, ""),
        ("AC-4", "Results reproducible from config + stored data", "run_pipeline + manifest", "`scripts/run_pipeline.py`", tf("test_analysis_repro.py"), C if exists("reports/run_manifest.json") else P, ""),
        ("AC-5", "Gross and net results + out-of-sample", "backtest_summary (gross/net by split), walk-forward", "`backtesting/pipeline.py`", tf("test_signals_backtest.py"), C if exists("reports/tables/backtest_summary.csv") else P, ""),
        ("AC-6", "Document coverage gaps, assumptions, limitations", "Coverage report, source decision log, report limitations", "`docs/DATA_COVERAGE.md`, `docs/SOURCE_DECISION_LOG.md`", "-", C, ""),
    ]
    df = pd.DataFrame(R, columns=["ID", "Requirement", "Implemented functionality", "Code / files", "Test evidence", "Status", "Limitations"])
    counts = df["Status"].value_counts().to_dict()
    L = ["# FINAL PROJECT COMPLETION REPORT", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `scripts/build_completion_report.py`. "
         "Statuses that depend on outcomes are computed from artifacts on disk.", "",
         "## Summary", "",
         f"* **Tests:** {t['tests']} run, {t['failures']} failures, {t['errors']} errors, {t['skipped']} skipped "
         f"({t['time']:.0f} s). **Line coverage: {cov:.1f}%** (SRS target 70%)." if cov is not None else "* Tests: not recorded",
         f"* **Gold v2:** {gman.get('rows', 0):,} scored text units; complete = {gman.get('complete')}; SHA-256 `{str(gman.get('sha256', ''))[:16]}…`.",
         "* **Gold v2 independent audit** (`scripts/verify_gold_v2.py` → `docs/GOLD_V2_VERIFICATION.md`): "
         + (lambda v: f"{v.get('eligible_units', 0):,} eligible units, {v.get('eligible_missing_from_gold')} missing, "
            f"{v.get('duplicate_rows')} duplicates, FinBERT {v.get('finbert_scored', 0):,}/{v.get('finbert_expected', 0):,} "
            f"scored, {v.get('finbert_failed')} failed; verdict complete = {v.get('verdict_complete')}.")(
             json.loads((ROOT / 'reports' / 'tables' / 'gold_v2_verification.json').read_text())
             if (ROOT / 'reports' / 'tables' / 'gold_v2_verification.json').exists() else {}),
         f"* **Requirement status counts:** {counts}.", "",
         "## Requirement mapping", "", "| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    for r in df.itertuples(index=False):
        L.append("| " + " | ".join(str(x).replace("|", "/") for x in r) + " |")
    L += ["", "## Requirements that remain blocked or partially implemented", ""]
    for r in df[df["Status"].isin([B, P, A])].itertuples(index=False):
        L.append(f"* **{r.ID}** ({r.Status}): {r.Limitations or r._2}")
    L += ["", "## Deliverables", "",
          "| Deliverable | Location |", "|---|---|",
          "| Source code | `src/alpha_engine/` (ingestion, engineering, sentiment, signals, backtesting, reporting) |",
          "| Directory structure / technical docs | `docs/TECHNICAL_DOCUMENTATION.md`, `README.md` |",
          "| Requirements reconciliation | `docs/REQUIREMENTS_RECONCILIATION.md` (updated) |",
          "| Installation + one-command pipeline | `docs/TECHNICAL_DOCUMENTATION.md` §1–2, `scripts/run_pipeline.py` |",
          "| Data coverage report | `docs/DATA_COVERAGE.md`, `docs/UNIVERSE_SELECTION.md`, `docs/SOURCE_DECISION_LOG.md` |",
          f"| Final Gold dataset | `{D}\\gold\\sentiment\\gold_sentiment_v2.parquet` (+ .sha256, manifest); Gold v1 preserved |",
          f"| Signal outputs | `{D}\\gold\\signals\\` + `reports/tables/event_study.csv`, `panel_ic*.csv`, `panel_terciles.csv`, `incremental.csv` |",
          f"| Backtesting results | `{D}\\gold\\backtest\\` + `reports/tables/backtest_summary.csv`, `cost_sensitivity.csv`, `walk_forward_choices.csv` |",
          "| Final research report | `reports/FINAL_RESEARCH_REPORT.md` (+ `reports/figures/`, `reports/run_manifest.json`) |",
          "| Test results + coverage | `reports/tests/junit.xml`, `reports/tests/coverage.json` |",
          "| Gold v2 completeness audit | `docs/GOLD_V2_VERIFICATION.md`, `reports/tables/gold_v2_verification.json` |",
          "| Research dashboard (read-only) | `dashboard/app.py`, `docs/DASHBOARD.md` |",
          "| Exploratory notebook (executed on final Gold v2) | `notebooks/01_explore_gold_v2.ipynb` |",
          "| VectorBT cross-check | `reports/tables/vectorbt_crosscheck.json` |", ""]
    (ROOT / "FINAL_PROJECT_COMPLETION_REPORT.md").write_text("\n".join(L), encoding="utf-8")
    print("written", counts)


if __name__ == "__main__":
    main()
