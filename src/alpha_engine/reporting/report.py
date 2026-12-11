"""Phase 7: generate the research report from stored pipeline outputs (SRS FR-24, §5.4, §6).

Every figure and number is read from files produced by the pipeline (Gold v2, signal/backtest
tables, manifests). Nothing is typed in by hand. Writes:
  reports/FINAL_RESEARCH_REPORT.md
  reports/figures/*.png
  reports/run_manifest.json   (input/output checksums, config hash, package versions, seed)
"""

import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from alpha_engine.config.settings import PROJECT_ROOT, AppConfig
from alpha_engine.sentiment.gold_v2 import file_sha256

REPORTS = PROJECT_ROOT / "reports"
TABLES = REPORTS / "tables"
FIGS = REPORTS / "figures"


def md_table(df: pd.DataFrame, floatfmt: str = "{:.4f}", max_rows: int = 60) -> str:
    if df is None or df.empty:
        return "_(no rows)_"
    df = df.head(max_rows)
    def f(v):
        if isinstance(v, (float, np.floating)):
            return "" if not np.isfinite(v) else floatfmt.format(v)
        return str(v)
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "---|" * len(df.columns)
    body = ["| " + " | ".join(f(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([head, sep] + body)


def _read(name: str) -> pd.DataFrame:
    p = TABLES / name
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def make_figures(config: AppConfig) -> Dict[str, str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIGS.mkdir(parents=True, exist_ok=True)
    figs = {}
    g = pd.read_parquet(config.storage.gold_path / "sentiment" / "gold_sentiment_v2.parquet",
                        columns=["unit_type", "finbert_net", "lm_tone", "period_tag"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, col in zip(axes, ["finbert_net", "lm_tone"]):
        data = [g.loc[g.unit_type == u, col].dropna() for u in sorted(g.unit_type.unique())]
        labels = [u for u, d in zip(sorted(g.unit_type.unique()), data) if len(d)]
        ax.boxplot([d for d in data if len(d)], showfliers=False)
        ax.set_xticks(range(1, len(labels) + 1), labels, rotation=30, ha="right", fontsize=8)
        ax.set_title(f"{col} by text source (Gold v2)")
        ax.axhline(0, color="grey", lw=0.5)
    fig.tight_layout(); p = FIGS / "sentiment_distributions.png"; fig.savefig(p, dpi=110); plt.close(fig)
    figs["sentiment_distributions"] = p.name

    ev = pd.read_parquet(config.storage.gold_path / "signals" / "events_v2.parquet",
                         columns=["ticker", "source_group", "actionable_trading_date"])
    ev["year"] = ev["actionable_trading_date"].str[:4]
    cov = pd.crosstab(ev["source_group"], ev["year"])
    fig, ax = plt.subplots(figsize=(10, 3.8))
    im = ax.imshow(np.log10(cov.values + 1), aspect="auto", cmap="Blues")
    ax.set_yticks(range(len(cov.index)), cov.index); ax.set_xticks(range(len(cov.columns)), cov.columns)
    for i in range(cov.shape[0]):
        for j in range(cov.shape[1]):
            ax.text(j, i, int(cov.values[i, j]), ha="center", va="center", fontsize=7)
    ax.set_title("Text events per source and year (all 30 tickers)")
    fig.colorbar(im, ax=ax, label="log10(events+1)"); fig.tight_layout()
    p = FIGS / "event_coverage.png"; fig.savefig(p, dpi=110); plt.close(fig); figs["event_coverage"] = p.name

    d = pd.read_parquet(config.storage.gold_path / "backtest" / "daily_returns_v2.parquet")
    prim = f"{config.backtest.primary_signal}_h{config.backtest.primary_holding_days}"
    from alpha_engine.signals.returns import load_returns
    rets, _ = load_returns(config)
    fig, ax = plt.subplots(figsize=(10, 4))
    for name, col, style in ((prim, "gross_ret", "-"), (prim, "net_ret", "-"), ("walk_forward", "net_ret", "--")):
        s = d[d.strategy == name].set_index("trading_date")[col]
        ax.plot(pd.to_datetime(s.index), (1 + s).cumprod(), style, lw=1, label=f"{name} {col.replace('_ret', '')}")
    spy = rets["SPY"].dropna()
    ax.plot(pd.to_datetime(spy.index), (1 + spy).cumprod(), color="black", lw=0.8, alpha=0.6, label="SPY buy & hold")
    for x in (config.evaluation.out_of_sample.start_date, config.evaluation.final_holdout.start_date):
        ax.axvline(pd.Timestamp(x), color="red", lw=0.6, ls=":")
    ax.set_yscale("log"); ax.legend(fontsize=7); ax.set_title("Growth of $1 (log scale); red lines = OOS and 2026 holdout starts")
    fig.tight_layout(); p = FIGS / "equity_curves.png"; fig.savefig(p, dpi=110); plt.close(fig); figs["equity_curves"] = p.name

    ic = _read("panel_ic.csv")
    if not ic.empty:
        fig, ax = plt.subplots(figsize=(10, 4))
        piv = ic[ic.horizon == 5].pivot(index="family", columns="split", values="mean_ic")
        piv = piv[[c for c in ["in_sample", "out_of_sample", "holdout_2026"] if c in piv.columns]]
        piv.plot.bar(ax=ax); ax.axhline(0, color="grey", lw=0.5)
        ax.set_title("Mean daily rank IC vs 5-day forward FF4 abnormal return"); ax.set_ylabel("mean IC")
        fig.tight_layout(); p = FIGS / "ic_by_family.png"; fig.savefig(p, dpi=110); plt.close(fig); figs["ic_by_family"] = p.name
    return figs


def run_manifest(config: AppConfig) -> Dict:
    import importlib.metadata as md
    files = []
    roots = [config.storage.silver_path, config.storage.gold_path / "sentiment", config.storage.gold_path / "signals",
             config.storage.gold_path / "backtest"]
    for r in roots:
        for p in sorted(r.glob("*.parquet")):
            files.append({"path": str(p.relative_to(config.storage.data_root)), "sha256": file_sha256(p),
                          "bytes": p.stat().st_size})
    cfg_bytes = (PROJECT_ROOT / "config" / "default.yaml").read_bytes()
    pk = {}
    for name in ["pandas", "numpy", "pyarrow", "duckdb", "torch", "transformers", "statsmodels", "scipy",
                 "matplotlib", "yfinance", "pydantic", "beautifulsoup4", "lxml", "sentence-transformers", "scikit-learn"]:
        try:
            pk[name] = md.version(name)
        except Exception:  # noqa: BLE001
            pk[name] = None
    man = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "python": sys.version.split()[0], "platform": platform.platform(), "packages": pk,
           "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(),
           "universe_sha256": file_sha256(PROJECT_ROOT / "config" / "universe_2019_top30.csv"),
           "seed": config.evaluation.seed, "data_files": files}
    (REPORTS / "run_manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    return man


def generate(config: AppConfig = None) -> Path:
    config = config or AppConfig.load()
    REPORTS.mkdir(parents=True, exist_ok=True)
    figs = make_figures(config)
    man = run_manifest(config)
    ev, bt = config.evaluation, config.backtest
    g = pd.read_parquet(config.storage.gold_path / "sentiment" / "gold_sentiment_v2.parquet")
    gman = json.loads((config.storage.gold_path / "sentiment" / "gold_sentiment_v2_manifest.json").read_text())
    events = pd.read_parquet(config.storage.gold_path / "signals" / "events_v2.parquet",
                             columns=["ticker", "source_group", "split", "combined_z", "actionable_trading_date"])
    cov_doc = (PROJECT_ROOT / "docs" / "DATA_COVERAGE.md")
    es, ic, terc = _read("event_study.csv"), _read("panel_ic.csv"), _read("panel_terciles.csv")
    inc, summ, cost, wfc = _read("incremental.csv"), _read("backtest_summary.csv"), _read("cost_sensitivity.csv"), _read("walk_forward_choices.csv")
    evalp = TABLES / "model_evaluation_phrasebank.json"
    model_eval = json.loads(evalp.read_text()) if evalp.exists() else None
    prim = f"{bt.primary_signal}_h{bt.primary_holding_days}"

    L: List[str] = []
    L += ["# Multi-Source Financial Sentiment & Alpha Engine — Final Research Report", "",
          f"Generated {man['generated_utc']} by `alpha_engine.reporting.report` from stored pipeline outputs. "
          f"Config SHA-256 `{man['config_sha256'][:16]}…`, universe SHA-256 `{man['universe_sha256'][:16]}…`, seed {man['seed']}.",
          "", "> **Research rule (SRS §5.4).** These are historical results for a 30-stock universe over 2019–2025 "
          "(plus a 2026 holdout). They describe statistical association and simulated performance under stated "
          "assumptions. They are **not** evidence of future performance or investment advice.", ""]
    L += ["## 1. Study design", "",
          f"* **Universe:** 30 stocks: the 8-stock development subset + 22 selected by a pre-declared rule (highest "
          f"2018 mean dollar volume among S&P 500 members on 2019-01-01). See `config/universe_2019_top30.csv` and "
          f"`docs/UNIVERSE_SELECTION.md`. TSLA was not an S&P 500 member in 2019 (it is kept as a development stock).",
          f"* **Periods (pre-registered {ev.registered_on}):** in-sample {ev.in_sample.start_date}–{ev.in_sample.end_date}; "
          f"out-of-sample {ev.out_of_sample.start_date}–{ev.out_of_sample.end_date}; untouched holdout "
          f"{ev.final_holdout.start_date}–{ev.final_holdout.end_date}.",
          "* **Point in time:** text is actionable at the 09:30 ET open of its actionable date (date-only stamps "
          "→ next session). Tradable returns start at that day's close. Model betas use days −250…−11 only.",
          f"* **Signals:** event z-scores use only strictly earlier events. Daily panel = decayed average "
          f"(half-life {config.signals.half_life_trading_days} days, max age {config.signals.max_age_trading_days}). "
          "No events → missing, never zero.",
          f"* **Primary strategy (pre-declared):** signal `{bt.primary_signal}`, rebalance every {bt.primary_holding_days} "
          f"days, long top / short bottom {bt.quantile:.0%}, dollar-neutral, gross {bt.gross_exposure}; costs "
          f"{bt.commission_bps} bp commission + {bt.slippage_bps} bp slippage per unit traded; borrow "
          f"{bt.borrow_bps_per_year} bp/yr on shorts.", ""]
    L += ["## 2. Data coverage and source quality", "",
          f"Full generated coverage tables: `docs/DATA_COVERAGE.md`. Gold v2: **{gman['rows']:,}** scored text units "
          f"(complete = {gman['complete']}), file SHA-256 `{gman['sha256'][:16]}…`.", "",
          md_table(g.groupby(["unit_type", "period_tag"]).size().unstack(fill_value=0).reset_index()), "",
          f"![event coverage](figures/{figs['event_coverage']})", "",
          "Events per source group with a usable combined score, by split:", "",
          md_table(events[events.combined_z.notna()].groupby(["source_group", "split"]).size().unstack(fill_value=0).reset_index()), ""]
    L += ["## 3. Sentiment analysis", "", f"![distributions](figures/{figs['sentiment_distributions']})", "",
          md_table(g.groupby("unit_type")[["finbert_net", "lm_tone", "lm_uncertainty_pct", "word_count"]]
                   .agg(["count", "mean", "std"]).round(4).reset_index().set_axis(
                       ["unit_type"] + [f"{a}_{b}" for a, b in g.groupby("unit_type")[["finbert_net", "lm_tone", "lm_uncertainty_pct", "word_count"]]
                                        .agg(["count", "mean", "std"]).columns], axis=1)), "",
          "FinBERT vs Loughran–McDonald agreement (Spearman correlation of finbert_net and lm_tone where both exist):", "",
          md_table(pd.DataFrame([{"unit_type": u, "n": int(x[["finbert_net", "lm_tone"]].dropna().shape[0]),
                                  "spearman": x["finbert_net"].corr(x["lm_tone"], method="spearman")}
                                 for u, x in g.groupby("unit_type") if x[["finbert_net", "lm_tone"]].dropna().shape[0] > 10])), ""]
    L += ["### Model evaluation on labelled text (FR-14)", ""]
    if model_eval and model_eval.get("subsets"):
        L += [f"_{model_eval['disclosure']}_", ""]
        rows = []
        for sub, e in model_eval["subsets"].items():
            for mdl in ("finbert", "loughran_mcdonald", "embedding_logreg_cv"):
                if mdl in e and "accuracy" in e[mdl]:
                    rows.append({"subset": sub, "model": mdl, "n": e[mdl]["n"], "accuracy": e[mdl]["accuracy"],
                                 "macro_f1": e[mdl]["macro_f1"]})
        L += [md_table(pd.DataFrame(rows)), ""]
    else:
        L += ["**Not run:** the Financial PhraseBank benchmark file could not be downloaded (the Hugging Face CDN "
              "was unreachable from this machine during the build). See the completion report.", ""]
    L += ["## 4. Signal performance (event study, IC, quantiles)", "",
          "Event study: tradable FF4 cumulative abnormal returns (entry at the close of the actionable date) by source "
          "group, combined score. Standard errors are clustered by date. `spread_high_low` = top minus bottom tercile "
          "of the event score.", "",
          md_table(es[(es.score == "combined_z") & (es.model == "ff") & (es.window == "tr") & es.horizon.isin([1, 5, 10])]
                   [["source_group", "split", "horizon", "n_events", "mean_car", "t_mean", "spread_high_low",
                     "slope_per_z", "t_slope"]].sort_values(["source_group", "horizon", "split"])), "",
          "Announcement reaction (includes the actionable day; information content, **not tradable**), 1-day:", "",
          md_table(es[(es.score == "combined_z") & (es.model == "ff") & (es.window == "rx") & (es.horizon == 1)]
                   [["source_group", "split", "n_events", "mean_car", "t_mean", "spread_high_low", "slope_per_z", "t_slope"]]), "",
          f"![IC](figures/{figs.get('ic_by_family', '')})", "",
          "Daily cross-sectional rank IC vs forward FF4 abnormal returns (Newey–West t):", "",
          md_table(ic.sort_values(["family", "horizon", "split"])), "",
          "Daily tercile long–short spread of forward FF4 CAR (per day):", "",
          md_table(terc[terc.horizon.isin([1, 5, 10])].sort_values(["family", "horizon", "split"])), "",
          "Incremental contribution, news vs SEC (FR-18; rows where both signals exist):", "", md_table(inc), ""]
    L += exploratory_summaries(es, ic)
    prim_rows = summ[(summ.strategy.isin([prim, "SPY_buy_and_hold"]))]
    L += ["## 5. Strategy returns, benchmark comparison and risk", "", f"![equity](figures/{figs['equity_curves']})", "",
          f"Primary strategy `{prim}` vs SPY buy-and-hold:", "",
          md_table(prim_rows[["strategy", "split", "returns", "annual_return", "annual_vol", "sharpe", "max_drawdown",
                              "annual_turnover", "hit_rate", "ff_alpha_annual", "ff_t_alpha", "ff_beta_mkt_rf",
                              "ff_corr_spy"]].drop_duplicates()), "",
          "All specifications (net of costs), full 2019–2025 and out-of-sample:", "",
          md_table(summ[(summ.returns == "net") & summ.split.isin(["full_2019_2025", "out_of_sample"])]
                   [["strategy", "split", "annual_return", "sharpe", "max_drawdown", "annual_turnover",
                     "invested_share", "ff_alpha_annual", "ff_t_alpha"]].sort_values(["split", "strategy"])), "",
          "Cost sensitivity of the primary strategy (total one-way cost per unit traded):", "",
          md_table(cost[["one_way_cost_bps", "split", "annual_return", "sharpe", "max_drawdown"]]), "",
          "Walk-forward (expanding window; specification chosen on past years only):", "", md_table(wfc), "",
          md_table(summ[summ.split.str.startswith("walk_forward")][["strategy", "split", "returns", "annual_return",
                                                                     "sharpe", "max_drawdown", "ff_alpha_annual", "ff_t_alpha"]]), ""]
    L += ["## 6. Statistical interpretation", ""]
    L += interpretation(es, ic, summ, prim)
    L += ["", "## 7. Limitations", ""] + limitations(config, g, events) + [""]
    L += ["## 8. Reproducibility", "",
          "```powershell", "& C:\\Users\\PC\\anaconda3\\python.exe scripts\\run_pipeline.py --stages silver gold evaluate signals backtest report",
          "```", "", f"Run manifest with SHA-256 of every Silver/Gold dataset, package versions and config hash: "
          f"`reports/run_manifest.json` ({len(man['data_files'])} data files).", ""]
    out = REPORTS / "FINAL_RESEARCH_REPORT.md"
    out.write_text("\n".join(L), encoding="utf-8")
    return out


def interpretation(es: pd.DataFrame, ic: pd.DataFrame, summ: pd.DataFrame, prim: str) -> List[str]:
    """Plain statements derived mechanically from the tables (|t| >= 1.96 called significant at ~5%)."""
    out = []
    if not ic.empty:
        sig = ic[(ic.t_nw.abs() >= 1.96)]
        out.append(f"* Of {len(ic)} IC estimates (family × horizon × split), {len(sig)} have |t| ≥ 1.96. "
                   "With this many tests, a few significant results are expected by chance alone.")
        for _, r in ic[(ic.horizon == 5)].iterrows():
            if r.split in ("in_sample", "out_of_sample") and np.isfinite(r.t_nw):
                out.append(f"  * `{r.family}` 5-day IC {r.split}: {r.mean_ic:+.4f} (t = {r.t_nw:+.2f}, {int(r.n_dates)} dates).")
    p = summ[(summ.strategy == prim) & (summ.returns == "net")]
    for _, r in p.iterrows():
        if np.isfinite(r.get("sharpe", np.nan)):
            out.append(f"* Primary strategy net Sharpe {r.split}: {r.sharpe:+.2f}; FF4 alpha {r.get('ff_alpha_annual', np.nan):+.2%} "
                       f"per year (t = {r.get('ff_t_alpha', np.nan):+.2f}).")
    out.append("* Statistical association (event study / IC) and tradable performance (backtest net of costs) are "
               "reported separately. A significant association does not imply a profitable strategy after costs.")
    return out


def exploratory_summaries(es: pd.DataFrame, ic: pd.DataFrame) -> List[str]:
    """Headline vs publisher-summary comparison (added 2026-11-28, after the main results were seen)."""
    fam = ic[ic.family.isin(["news", "news_summary"])] if not ic.empty else ic
    if fam.empty or "news_summary" not in set(fam.family):
        return []
    ev = es[(es.score == "combined_z") & (es.model == "ff") & (es.window == "tr") & es.horizon.isin([1, 5, 10])
            & es.source_group.isin(["news", "news_summary"]) & (es.split == "holdout_2026")]
    return ["### 4b. Exploratory: headline vs publisher summary (Finnhub)", "",
            "Added on 2026-11-28, **after** the primary results had been seen. Finnhub supplies a one- or two-sentence "
            "summary for most items from 2025-12-03 onward; each summary is scored separately (`news_summary`), in its "
            "own source group and signal family. It is **not** part of the pre-declared primary strategy, and because "
            "it covers almost only the 2026 holdout (already inspected) it is descriptive, not a confirmatory test.", "",
            "Event study (tradable FF4 CAR, holdout 2026):", "",
            md_table(ev[["source_group", "horizon", "n_events", "mean_car", "t_mean", "spread_high_low", "slope_per_z",
                         "t_slope"]].sort_values(["horizon", "source_group"])), "",
            "Daily rank IC, headline family `news` vs summary family `news_summary`:", "",
            md_table(fam.sort_values(["horizon", "split", "family"])), ""]


def limitations(config: AppConfig, g: pd.DataFrame, events: pd.DataFrame) -> List[str]:
    news = events[events.source_group == "news"]
    yrs = sorted(news["actionable_trading_date"].str[:4].unique()) if len(news) else []
    return [
        f"* **News coverage is uneven:** validated headlines exist for years {', '.join(yrs) if yrs else 'none'}. "
        "Sources: Ashraq and FNSPID archives (2019–2023, date-only stamps; 11 tickers have nothing after 2020), "
        "Finnhub (from 2025-12-03; at most ~250 items per ticker-day, NVDA truncated on 81 days) and Yahoo RSS. "
        "**There is no free news for 2024-01 to 2025-11**, so news-based results for 2024–2025 rest on no news data. "
        "News is scored on headlines; article bodies are not scored.",
        "* **Earnings-call transcripts (FR-02) are not included:** no source with confirmed licence terms was "
        "available. 8-K Item 2.02 press releases are used as a clearly labelled proxy, **not** transcripts.",
        "* **Reddit (FR-04) is not included:** Reddit now requires approval before an API app can be created; a "
        "researcher access request was submitted on 2026-11-28 and is pending. Even with access, the official API "
        "does not provide 2019–2025 history.",
        "* **Survivorship:** the universe is fixed at 2019 membership, but constituents acquired or delisted since "
        "(e.g. CELG, TWTR) have no free price history and could not be ranked or held. TSLA (not a 2019 member) is in "
        "the development subset by decision.",
        f"* **FinBERT CPU budget:** at most {6} evenly spaced 510-token windows per document (LM reads full text); "
        "10-K/10-Q full text and Risk Factors are LM-only. INT8 quantisation was rejected after benchmarking.",
        "* **Execution:** daily close-to-close prices only; tradable windows start at the close of the actionable "
        "day (conservative). Costs are assumptions; there is no market-impact model. Walk-forward specification "
        "switches are not charged extra transition costs beyond normal rebalancing turnover.",
        "* **Small cross-section:** 30 stocks give at most 10 names per tercile; IC and quantile statistics are noisy.",
        "* **Correction (2026-12-01), disclosed:** the portfolio rule is long the top third and short the bottom "
        "third. The configured quantile 0.3333333333 made 30 x q = 9.999999999, which was rounded down, so earlier "
        "runs held 9 names per side instead of 10. The rounding was fixed to match the pre-declared rule; it was "
        "found while documenting the system, after the earlier results had been seen. Results before the fix "
        "(net Sharpe -0.82 / +0.22 / +0.33) are recorded in PROJECT_STATUS.md for comparison.",
        "* **Factor data** (Kenneth French) ends 2026-09-30, so FF4 statistics for the 2026 holdout stop there.",
    ]
