"""Exploratory news_summary units (2026-11-28): eligibility, routing, and isolation from the primary families."""

import numpy as np
import pandas as pd
import pytest

from alpha_engine.config.settings import AppConfig
from alpha_engine.sentiment import gold_v2
from alpha_engine.sentiment.gold_v2 import GoldV2Builder
from alpha_engine.signals import events as ev_mod

from test_gold_v2_builder import StubFinBert, _silver


@pytest.fixture
def builder(tmp_path, monkeypatch):
    monkeypatch.setattr(gold_v2, "hf_revision", lambda *a, **k: "stub-rev")
    silver = _silver(tmp_path)
    news = pd.read_parquet(silver / "silver_financial_news.parquet")
    extra = news.iloc[[0, 0, 0]].copy()
    extra["silver_hash"] = ["n3", "n4", "n5"]
    extra["headline"] = ["Apple beats estimates", "Apple cuts guidance", "Apple event"]
    news = pd.concat([news, extra], ignore_index=True)
    news["summary"] = [
        "Apple shares fell 3% after a downgrade citing weak iPhone demand.",  # n1: real summary
        "Summary of an ambiguous story",                                     # n2: ambiguous, ineligible
        "apple beats estimates",                                             # n3: repeats headline, skipped
        None,                                                                # n4: no summary
        "x " * 1500,                                                         # n5: long, chunked path
    ]
    news.to_parquet(silver / "silver_financial_news.parquet", index=False)
    b = GoldV2Builder(AppConfig.load(), quantized=False)
    b.silver, b.out_dir, b.cache_dir = silver, tmp_path / "gold", tmp_path / "cache"
    b._finbert = StubFinBert()
    return b


def test_summary_units_only_for_validated_distinct_summaries(builder):
    u = builder.text_units()
    s = u[u.unit_type == "news_summary"].set_index("unit_id")
    assert set(s.index) == {"n1:summary", "n5:summary"}
    assert s.loc["n1:summary", "actionable_trading_date"] == "2020-01-02"   # same PIT date as its headline
    assert s.loc["n1:summary", "text"].startswith("Apple shares fell")


def test_summaries_are_scored_by_finbert_and_lm(builder):
    StubFinBert.calls = 0
    man = builder.build()
    g = pd.read_parquet(builder.out_dir / "gold_sentiment_v2.parquet").set_index("unit_id")
    assert man["complete"]
    assert g.loc["n1:summary", "finbert_label"] == "negative"              # short batch path
    assert g.loc["n5:summary", "finbert_label"] == "positive"              # long chunked path
    assert not np.isnan(g.loc["n1:summary", "lm_negative_pct"])


def test_primary_families_exclude_exploratory_groups():
    for fam in ("combined", "news", "sec", "finbert", "lm", "uncertainty", "tone_change"):
        groups = ev_mod.PANEL_FAMILIES[fam][1]
        assert groups is not None and not set(groups) & set(ev_mod.EXPLORATORY_GROUPS), fam
    assert ev_mod.PANEL_FAMILIES["news_summary"][1] == ["news_summary"]
    assert ev_mod.GROUP_OF_UNIT["news_summary"] == "news_summary"


def test_summary_events_do_not_move_the_combined_signal():
    cal = [f"2020-01-{d:02d}" for d in range(1, 11)]
    base = pd.DataFrame({"ticker": "AAPL", "actionable_trading_date": ["2020-01-02"], "source_group": ["news"],
                         "combined_z": [1.0], "finbert_z": [1.0], "lm_z": [1.0], "unc_z": [0.0], "change_z": [np.nan]})
    summ = base.assign(source_group="news_summary", combined_z=-5.0, finbert_z=-5.0, lm_z=-5.0)
    cfg = AppConfig.load()
    p1 = ev_mod.build_panel(cfg, base, cal, ["AAPL"])
    p2 = ev_mod.build_panel(cfg, pd.concat([base, summ], ignore_index=True), cal, ["AAPL"])
    for fam in ("combined", "news", "finbert", "lm"):
        pd.testing.assert_series_equal(p1[f"sig_{fam}"], p2[f"sig_{fam}"])
    assert p2["sig_news_summary"].dropna().eq(-5.0).all()
