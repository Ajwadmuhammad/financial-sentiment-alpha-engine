"""End-to-end Gold v2 builder on a tiny synthetic Silver (temp dirs; FinBERT replaced by a deterministic stub).

Covers eligibility rules, the resumable cache, LM-only vs FinBERT routing, the manifest and checksum, and the
French-library factor parser. Never touches the real data root.
"""

import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

from alpha_engine.config.settings import AppConfig
from alpha_engine.ingestion.factors import parse_french_daily_csv
from alpha_engine.sentiment import gold_v2
from alpha_engine.sentiment.gold_v2 import GoldV2Builder, file_sha256, lm_measures


class StubFinBert:
    calls = 0

    def score(self, text):
        StubFinBert.calls += 1
        return {"finbert_positive": 0.6, "finbert_negative": 0.1, "finbert_neutral": 0.3, "n_tokens": 10,
                "n_chunks": 1, "n_chunks_scored": 1, "finbert_coverage": 1.0}

    def score_many_short(self, texts):
        StubFinBert.calls += len(texts)
        return [{"finbert_positive": 0.1, "finbert_negative": 0.7, "finbert_neutral": 0.2, "n_tokens": 5,
                 "n_chunks": 1, "n_chunks_scored": 1, "finbert_coverage": 1.0} for _ in texts]


def _silver(tmp_path):
    silver = tmp_path / "silver"
    silver.mkdir()
    base = dict(items=None, document_nature="x", accession_number="a", bronze_path="b",
                acceptance_timestamp_utc="2020-01-02T21:00:00Z", timestamp_precision="second",
                period_tag="historical_research_2019_2025", extractor_version="sec_text-1.4",
                actionable_trading_date="2020-01-03")
    docs = pd.DataFrame([
        {**base, "document_id": "d1", "ticker": "AAPL", "form": "10-K", "section": "mdna",
         "text": "Revenue growth was strong and profits improved despite losses."},
        {**base, "document_id": "d2", "ticker": "AAPL", "form": "10-K", "section": "risk_factors",
         "text": "Litigation and adverse losses may occur."},
        {**base, "document_id": "d3", "ticker": "AAPL", "form": "8-K", "section": "full_text",
         "text": "The company announced a new director."},
        {**base, "document_id": "d4", "ticker": "AAPL", "form": "10-K", "section": "mdna",
         "period_tag": "pre_research", "text": "Out of period text."},
        {**base, "document_id": "d5", "ticker": "MSFT", "form": "10-Q", "section": "mdna", "text": "   "},
    ])
    docs.to_parquet(silver / "silver_sec_documents.parquet", index=False)
    news = pd.DataFrame([
        {"silver_hash": "n1", "source": "rss", "ticker": "AAPL", "document_url": "u", "headline": "Apple shares fall",
         "publication_timestamp_utc": "2020-01-02T12:00:00Z", "actionable_trading_date": "2020-01-02",
         "timestamp_precision": "second", "period_tag": "historical_research_2019_2025",
         "link_status": "validated", "licence": "n/a"},
        {"silver_hash": "n2", "source": "rss", "ticker": "AAPL", "document_url": "u", "headline": "Market roundup",
         "publication_timestamp_utc": "2020-01-02T12:00:00Z", "actionable_trading_date": "2020-01-02",
         "timestamp_precision": "second", "period_tag": "historical_research_2019_2025",
         "link_status": "ambiguous", "licence": "n/a"},
    ])
    news.to_parquet(silver / "silver_financial_news.parquet", index=False)
    return silver


@pytest.fixture
def builder(tmp_path, monkeypatch):
    monkeypatch.setattr(gold_v2, "hf_revision", lambda *a, **k: "stub-rev")
    b = GoldV2Builder(AppConfig.load(), quantized=False)
    b.silver = _silver(tmp_path)
    b.out_dir = tmp_path / "gold" / "sentiment"
    b.cache_dir = tmp_path / "cache" / "sentiment_v2"
    b._finbert = StubFinBert()
    return b


def test_build_scores_only_eligible_units_and_writes_manifest(builder):
    StubFinBert.calls = 0
    man = builder.build()
    g = pd.read_parquet(builder.out_dir / "gold_sentiment_v2.parquet")
    assert man["complete"] and man["rows"] == man["units_total"] == 4  # d4 out of period, d5 empty, n2 ambiguous
    assert set(g["unit_id"]) == {"d1", "d2", "d3", "n1"}
    assert man["sha256"] == file_sha256(builder.out_dir / "gold_sentiment_v2.parquet")
    by = g.set_index("unit_id")
    assert by.loc["d3", "unit_type"] == "full_text_8k"
    # FinBERT only for headline + MD&A here; risk factors and 8-K full text are LM-only (NaN, never zero)
    assert np.isnan(by.loc["d2", "finbert_net"]) and np.isnan(by.loc["d3", "finbert_net"])
    assert by.loc["d1", "finbert_net"] == pytest.approx(0.5) and by.loc["d1", "finbert_label"] == "positive"
    assert by.loc["n1", "finbert_label"] == "negative"
    assert StubFinBert.calls == 2
    assert (by["model_revision"] == "stub-rev").all()


def test_rebuild_uses_cache_and_partial_runs_never_zero_fill(builder):
    builder.build()
    StubFinBert.calls = 0
    man = builder.build()
    assert StubFinBert.calls == 0 and man["stats"]["cached"] == 4 and man["stats"]["scored"] == 0
    units = builder.text_units()
    for p in builder.cache_dir.rglob("*.json.gz"):
        p.unlink()
    stats = builder.score_units(units, max_seconds=-1)  # time budget exhausted before long documents
    assert stats["remaining"] == 3 and stats["scored"] == 1
    g = builder.assemble(units)
    assert list(g["unit_id"]) == ["n1"]  # unscored units are absent, not zero-filled


def test_lm_measures_tone_is_nan_without_polarity_words(builder):
    r = lm_measures(builder.lm, "the company held a meeting on tuesday")
    assert np.isnan(r["lm_tone"]) and r["word_count"] > 0
    r2 = lm_measures(builder.lm, "")
    assert np.isnan(r2["lm_positive_pct"]) and np.isnan(r2["lm_net_per_1000_words"])


def test_parse_french_daily_csv():
    csv = ("This file was created by CMPT_ME_BEME_RETS\n\n,Mkt-RF,SMB,HML,RF\n20200102,  0.86, -0.97, -0.34, 0.006\n"
           "20200103, -0.67,  0.30,  0.01, 0.006\n\nCopyright 2026 Kenneth R. French\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("F-F_Research_Data_Factors_daily.CSV", csv)
    df = parse_french_daily_csv(buf.getvalue())
    assert list(df.columns) == ["date", "Mkt-RF", "SMB", "HML", "RF"] and len(df) == 2
    assert df["Mkt-RF"].iloc[1] == pytest.approx(-0.67)
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("x.csv", "nothing here\n")
    with pytest.raises(ValueError):
        parse_french_daily_csv(bad.getvalue())


def test_corrupt_cache_entry_is_set_aside_and_rescored(builder):
    """A zero-filled cache file (power loss) must not stop the build; it is kept as .corrupt, not deleted."""
    sha = "ab" + "0" * 62
    builder._store(sha, {"x": 1})
    assert builder._cached(sha) == {"x": 1}
    p = builder._cache_path(sha)
    p.write_bytes(b"\x00" * 64)
    assert builder._cached(sha) is None
    assert not p.exists() and p.with_name(p.name + ".corrupt").exists()
