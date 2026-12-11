"""Integrity checks of the REAL pipeline outputs (data integrity, PIT ordering, checksums, benchmarks).

These validate stored results rather than code paths; each test skips if its output is not built yet.
"""

import json

import numpy as np
import pandas as pd
import pytest

from alpha_engine.config.settings import PROJECT_ROOT, AppConfig
from alpha_engine.sentiment.gold_v2 import file_sha256

CFG = AppConfig.load()
GOLD = CFG.storage.gold_path


def _need(path):
    if not path.exists():
        pytest.skip(f"{path.name} not built")
    return path


def test_gold_v2_checksum_and_manifest():
    p = _need(GOLD / "sentiment" / "gold_sentiment_v2.parquet")
    recorded = p.with_suffix(".parquet.sha256").read_text().split()[0]
    assert recorded == file_sha256(p)
    man = json.loads((GOLD / "sentiment" / "gold_sentiment_v2_manifest.json").read_text())
    assert man["sha256"] == recorded and man["rows"] == len(pd.read_parquet(p, columns=["unit_id"]))


def test_gold_v2_contents_valid():
    g = pd.read_parquet(_need(GOLD / "sentiment" / "gold_sentiment_v2.parquet"))
    assert not g.duplicated(["unit_id", "unit_type"]).any()
    probs = g[["finbert_positive", "finbert_negative", "finbert_neutral"]].dropna()
    assert ((probs.sum(axis=1) - 1).abs() < 1e-4).all()
    assert g["lm_tone"].dropna().between(-1, 1).all()
    # FinBERT columns are NaN (never 0) exactly where FinBERT was not run
    not_run = g[~g["finbert_scored"].astype(bool)]
    assert not_run["finbert_positive"].isna().all()
    # provenance present on every row
    for c in ["model_revision", "lm_dictionary_sha256", "scorer_version", "source", "ticker", "actionable_trading_date"]:
        assert g[c].notna().all(), c
    # Gold v1 still present and untouched in shape
    v1 = pd.read_parquet(GOLD / "sentiment" / "gold_financial_sentiment.parquet")
    assert len(v1) == 440


def test_actionable_never_before_publication():
    g = pd.read_parquet(_need(GOLD / "sentiment" / "gold_sentiment_v2.parquet"),
                        columns=["published_at_utc", "actionable_trading_date", "timestamp_precision"])
    pub = g["published_at_utc"].str[:10]
    act = g["actionable_trading_date"].str[:10]
    assert (act >= pub.where(g["timestamp_precision"] == "second", "0000")).all()
    d = g[g["timestamp_precision"] == "date"]
    assert (d["actionable_trading_date"].str[:10] > d["published_at_utc"].str[:10]).all()


def test_events_and_panel_integrity():
    ev = pd.read_parquet(_need(GOLD / "signals" / "events_v2.parquet"))
    p = pd.read_parquet(_need(GOLD / "signals" / "panel_signals_v2.parquet"))
    # z-scores only after enough prior history in each group
    first = ev.sort_values("actionable_trading_date").groupby("source_group").head(CFG.signals.zscore_min_history)
    assert first["lm_z"].isna().all()
    # panel: signal present only where at least one contributing event exists
    assert (p.loc[p["sig_combined"].notna(), "n_combined"] > 0).all()
    assert p.loc[p["n_combined"] == 0, "sig_combined"].isna().all()
    assert not p.duplicated(["trading_date", "ticker"]).any()
    for f in ("events_v2.parquet", "panel_signals_v2.parquet", "forward_returns_v2.parquet"):
        path = GOLD / "signals" / f
        assert path.with_suffix(".parquet.sha256").read_text().split()[0] == file_sha256(path)


def test_backtest_summary_has_benchmark_and_splits():
    s = pd.read_csv(_need(PROJECT_ROOT / "reports" / "tables" / "backtest_summary.csv"))
    prim = f"{CFG.backtest.primary_signal}_h{CFG.backtest.primary_holding_days}"
    assert {"in_sample", "out_of_sample", "holdout_2026"} <= set(s[s.strategy == prim]["split"])
    assert (s.strategy == "SPY_buy_and_hold").any()
    net = s[(s.strategy == prim) & (s.returns == "net")].set_index("split")
    gross = s[(s.strategy == prim) & (s.returns == "gross")].set_index("split")
    assert (net["annual_return"] <= gross["annual_return"] + 1e-12).all()   # costs never help
    assert np.isfinite(net.loc["out_of_sample", "sharpe"])
