"""Gold v2 sentiment and model-evaluation tests (sentiment calculations, missing-data policy, provenance)."""

import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from alpha_engine.sentiment.evaluation import classification_report, lm_label, load_phrasebank
from alpha_engine.sentiment.gold_v2 import MAX_WINDOWS_PER_DOC, FinBertLongScorer, lm_measures
from alpha_engine.sentiment.loughran_mcdonald import LoughranMcDonaldClassifier


@pytest.fixture(scope="module")
def lm():
    return LoughranMcDonaldClassifier()


@pytest.fixture(scope="module")
def fb():
    return FinBertLongScorer(quantized=False, threads=2)


def test_lm_tone_is_nan_without_polarity_words(lm):
    m = lm_measures(lm, "The company will hold its annual meeting in Cupertino on Tuesday.")
    assert np.isnan(m["lm_tone"])                  # no evidence -> missing, not neutral zero
    assert m["word_count"] > 0 and m["lm_net_per_1000_words"] == 0.0


def test_lm_proportions_and_tone(lm):
    m = lm_measures(lm, "Strong growth and record profit offset a loss and impairment.")
    assert m["lm_positive_count"] >= 1 and m["lm_negative_count"] >= 1
    assert -1 <= m["lm_tone"] <= 1
    assert m["lm_negative_pct"] == pytest.approx(100 * m["lm_negative_count"] / m["word_count"])


def test_lm_empty_text_all_missing(lm):
    m = lm_measures(lm, "")
    assert m["word_count"] == 0 and np.isnan(m["lm_tone"]) and np.isnan(m["lm_negative_pct"])


def test_finbert_long_document_window_sampling_and_probabilities(fb):
    text = ("Revenue increased strongly and margins expanded to record levels. " * 400)
    r = fb.score(text)
    assert r["n_chunks"] > MAX_WINDOWS_PER_DOC and r["n_chunks_scored"] == MAX_WINDOWS_PER_DOC
    assert r["finbert_coverage"] == pytest.approx(MAX_WINDOWS_PER_DOC / r["n_chunks"])
    total = r["finbert_positive"] + r["finbert_negative"] + r["finbert_neutral"]
    assert total == pytest.approx(1.0, abs=1e-5)
    assert r["finbert_positive"] > r["finbert_negative"]


def test_finbert_short_batch_matches_single_window(fb):
    a = fb.score("The firm reported a severe loss and cut its dividend.")
    b = fb.score_many_short(["The firm reported a severe loss and cut its dividend."])[0]
    for k in ("finbert_positive", "finbert_negative", "finbert_neutral"):
        assert a[k] == pytest.approx(b[k], abs=1e-5)
    assert a["finbert_negative"] > 0.5


def test_finbert_empty_text_is_missing(fb):
    r = fb.score("")
    assert np.isnan(r["finbert_positive"]) and r["n_chunks"] == 0


# ------------------------------------------------------------------ evaluation
def _pb_zip() -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("FinancialPhraseBank-v1.0/Sentences_AllAgree.txt",
                   "Profit rose sharply .@positive\nSales fell .@negative\nThe meeting is on Monday .@neutral\nbad line\n".encode("latin-1"))
        z.writestr("FinancialPhraseBank-v1.0/Sentences_50Agree.txt", "x .@neutral\n".encode("latin-1"))
    buf.seek(0)
    return buf


def test_load_phrasebank_parses_labels(tmp_path):
    p = tmp_path / "pb.zip"
    p.write_bytes(_pb_zip().getvalue())
    df = load_phrasebank(p, "AllAgree")
    assert list(df["label"]) == ["positive", "negative", "neutral"] and len(df) == 3


def test_classification_report_values():
    rep = classification_report(["positive", "negative", "neutral", "neutral"],
                                ["positive", "neutral", "neutral", "neutral"])
    assert rep["accuracy"] == pytest.approx(0.75)
    assert rep["f1_positive"] == pytest.approx(1.0) and rep["f1_negative"] == 0.0
    assert rep["confusion"]["negative"]["neutral"] == 1


def test_lm_label_mapping():
    assert lm_label(0.5) == "positive" and lm_label(-0.2) == "negative"
    assert lm_label(float("nan")) == "neutral" and lm_label(0.0) == "neutral"
