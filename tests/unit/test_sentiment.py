"""Unit tests for Phase 4: Financial Sentiment Analysis Engine.

Covers:
- FinBERT classifier (positive / negative / neutral / empty / long-doc chunking)
- Loughran-McDonald classifier (positive / negative / empty / counts)
- Gold Parquet schema validity
- Duplicate prevention
- Ticker and actionable_date preservation in Gold output
"""

import hashlib
from pathlib import Path

import pandas as pd
import pytest

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def finbert():
    from alpha_engine.sentiment.finbert_model import FinBertClassifier
    clf = FinBertClassifier()
    clf.load_model()
    return clf


@pytest.fixture(scope="module")
def lm():
    from alpha_engine.sentiment.loughran_mcdonald import LoughranMcDonaldClassifier
    return LoughranMcDonaldClassifier()


@pytest.fixture(scope="module")
def gold_df():
    from alpha_engine.config.settings import AppConfig
    gold_path = AppConfig.load().storage.gold_path / "sentiment" / "gold_financial_sentiment.parquet"
    if not gold_path.exists():
        pytest.skip("Gold Parquet not yet generated — run full sentiment processing first.")
    return pd.read_parquet(gold_path)


# ---------------------------------------------------------------------------
# FinBERT tests
# ---------------------------------------------------------------------------

class TestFinBERT:
    """Tests for FinBertClassifier."""

    def test_finbert_positive_sentence(self, finbert):
        """Clear positive text should return 'positive' as the top label."""
        result = finbert.classify_single("The company's profit surged to a record high this quarter.")
        assert result["finbert_label"] == "positive", (
            f"Expected 'positive', got '{result['finbert_label']}'"
        )
        assert result["finbert_positive"] > 0.5, (
            f"Positive probability too low: {result['finbert_positive']}"
        )

    def test_finbert_negative_sentence(self, finbert):
        """Clear negative text should return 'negative' as the top label."""
        result = finbert.classify_single(
            "The company reported massive losses and filed for bankruptcy protection."
        )
        assert result["finbert_label"] == "negative", (
            f"Expected 'negative', got '{result['finbert_label']}'"
        )
        assert result["finbert_negative"] > 0.5, (
            f"Negative probability too low: {result['finbert_negative']}"
        )

    def test_finbert_neutral_sentence(self, finbert):
        """Factual/neutral text should return 'neutral' as the top label."""
        result = finbert.classify_single(
            "The company will release its quarterly earnings on the third Tuesday of next month."
        )
        assert result["finbert_label"] == "neutral", (
            f"Expected 'neutral', got '{result['finbert_label']}'"
        )

    def test_finbert_empty_text(self, finbert):
        """Empty string must return a safe default: neutral label with 1.0 confidence."""
        result = finbert.classify_single("")
        assert result["finbert_label"] == "neutral"
        assert result["finbert_confidence"] == 1.0
        assert result["finbert_positive"] == 0.0
        assert result["finbert_negative"] == 0.0
        assert result["finbert_neutral"] == 1.0

    def test_finbert_long_document_chunking(self, finbert):
        """Document longer than 150 words must be chunked and still produce a valid result."""
        long_text = (
            "Revenue increased significantly this year. "
            "The board expressed optimism about future growth. "
        ) * 50  # ~1600 words — well above chunk threshold

        chunks = finbert.chunk_text(long_text)
        assert len(chunks) > 1, "Long document should produce multiple chunks."

        result = finbert.classify_long_document(long_text)
        assert result["finbert_label"] in {"positive", "negative", "neutral"}
        prob_sum = result["finbert_positive"] + result["finbert_negative"] + result["finbert_neutral"]
        assert abs(prob_sum - 1.0) < 0.05, (
            f"Chunk-averaged probabilities should sum near 1.0, got {prob_sum:.4f}"
        )

    def test_finbert_result_keys(self, finbert):
        """Every result must have all five expected keys."""
        result = finbert.classify_single("Earnings exceeded analyst expectations.")
        expected_keys = {
            "finbert_positive", "finbert_negative", "finbert_neutral",
            "finbert_label", "finbert_confidence"
        }
        assert expected_keys == set(result.keys()), (
            f"Missing keys: {expected_keys - set(result.keys())}"
        )


# ---------------------------------------------------------------------------
# Loughran-McDonald tests
# ---------------------------------------------------------------------------

class TestLoughranMcDonald:
    """Tests for LoughranMcDonaldClassifier."""

    def test_lm_positive_words(self, lm):
        """Text containing known LM-positive words must return a score > 0."""
        result = lm.classify_text("growth improvement exceeded profitable beneficial")
        assert result["lm_sentiment_score"] > 0, (
            f"Expected positive LM score, got {result['lm_sentiment_score']}"
        )
        assert result["lm_positive_count"] > 0, "Should detect at least one positive word."

    def test_lm_negative_words(self, lm):
        """Text containing known LM-negative words must return a score < 0."""
        result = lm.classify_text("loss decline failure defaulted liability lawsuit")
        assert result["lm_sentiment_score"] < 0, (
            f"Expected negative LM score, got {result['lm_sentiment_score']}"
        )
        assert result["lm_negative_count"] > 0, "Should detect at least one negative word."

    def test_lm_empty_text(self, lm):
        """Empty text must return all-zero counts and a score of 0.0."""
        result = lm.classify_text("")
        assert result["lm_positive_count"] == 0
        assert result["lm_negative_count"] == 0
        assert result["lm_uncertainty_count"] == 0
        assert result["lm_litigious_count"] == 0
        assert result["lm_constraining_count"] == 0
        assert result["lm_sentiment_score"] == 0.0

    def test_lm_category_counts_add_up(self, lm):
        """Total word count must be >= sum of all category counts."""
        text = "loss lawsuit liability failure declined risk uncertain restrain"
        result = lm.classify_text(text)
        total = result["total_words"]
        cat_sum = (
            result["lm_positive_count"]
            + result["lm_negative_count"]
            + result["lm_uncertainty_count"]
            + result["lm_litigious_count"]
            + result["lm_constraining_count"]
        )
        assert cat_sum <= total, (
            f"Category sum ({cat_sum}) must not exceed total word count ({total})"
        )

    def test_lm_score_bounded(self, lm):
        """Sentiment score must always be in [-1, 1]."""
        for text in [
            "great excellent profit growth superior",
            "loss failure defaulted bankrupt adverse",
            "the company will announce results quarterly",
            "",
        ]:
            result = lm.classify_text(text)
            score = result["lm_sentiment_score"]
            assert -1.0 <= score <= 1.0, (
                f"Score {score} out of bounds for text: '{text[:50]}'"
            )

    def test_lm_dictionary_loaded(self, lm):
        """The dictionary must have loaded the expected word counts."""
        assert lm.is_loaded, "LM dictionary must be loaded."
        assert len(lm.categories["Negative"]) >= 2000, (
            f"Expected >=2000 negative words, got {len(lm.categories['Negative'])}"
        )
        assert len(lm.categories["Positive"]) >= 300, (
            f"Expected >=300 positive words, got {len(lm.categories['Positive'])}"
        )


# ---------------------------------------------------------------------------
# Gold Layer tests
# ---------------------------------------------------------------------------

class TestGoldSchema:
    """Validates Gold Parquet output structure and content."""

    EXPECTED_COLUMNS = {
        "record_id", "source", "ticker", "period_tag",
        "published_at", "actionable_date", "text_snippet",
        "finbert_positive", "finbert_negative", "finbert_neutral",
        "finbert_label", "finbert_confidence",
        "lm_positive_count", "lm_negative_count", "lm_uncertainty_count",
        "lm_litigious_count", "lm_constraining_count", "lm_superfluous_count",
        "lm_sentiment_score", "model_name", "model_version", "processed_at",
    }

    def test_gold_schema_all_columns_present(self, gold_df):
        """Gold Parquet must contain all 22 expected columns."""
        actual = set(gold_df.columns)
        missing = self.EXPECTED_COLUMNS - actual
        assert not missing, f"Missing columns in Gold output: {missing}"

    def test_gold_no_null_record_ids(self, gold_df):
        """No record_id may be null — dedup depends on this field."""
        null_count = gold_df["record_id"].isna().sum()
        assert null_count == 0, f"{null_count} null record_ids found in Gold output."

    def test_gold_finbert_label_values(self, gold_df):
        """finbert_label must only contain 'positive', 'negative', or 'neutral'."""
        valid = {"positive", "negative", "neutral"}
        bad = set(gold_df["finbert_label"].unique()) - valid
        assert not bad, f"Unexpected finbert_label values: {bad}"

    def test_gold_finbert_probabilities_sum_to_one(self, gold_df):
        """FinBERT probabilities must sum to approximately 1.0 for every row."""
        prob_sum = (
            gold_df["finbert_positive"]
            + gold_df["finbert_negative"]
            + gold_df["finbert_neutral"]
        )
        out_of_range = prob_sum[(prob_sum < 0.98) | (prob_sum > 1.02)]
        assert len(out_of_range) == 0, (
            f"{len(out_of_range)} rows have FinBERT probability sums outside [0.98, 1.02]."
        )

    def test_gold_lm_score_bounded(self, gold_df):
        """lm_sentiment_score must be in [-1, 1] for every row."""
        bad = gold_df[
            (gold_df["lm_sentiment_score"] < -1.0) | (gold_df["lm_sentiment_score"] > 1.0)
        ]
        assert len(bad) == 0, f"{len(bad)} rows have lm_sentiment_score outside [-1, 1]."

    def test_gold_no_duplicate_record_ids(self, gold_df):
        """No duplicate record_ids — dedup must be working correctly."""
        dupes = gold_df["record_id"].duplicated().sum()
        assert dupes == 0, f"{dupes} duplicate record_ids found in Gold output."

    def test_gold_ticker_not_null_for_news(self, gold_df):
        """News-sourced records must have a non-null ticker."""
        news_rows = gold_df[gold_df["source"].str.contains("news", case=False, na=False)]
        if len(news_rows) > 0:
            null_tickers = news_rows["ticker"].isna().sum()
            assert null_tickers == 0, (
                f"{null_tickers} news rows have null tickers in Gold output."
            )

    def test_gold_actionable_date_not_null(self, gold_df):
        """actionable_date must not be null for any Gold record."""
        null_count = gold_df["actionable_date"].isna().sum()
        assert null_count == 0, (
            f"{null_count} records have null actionable_date in Gold output."
        )

    def test_gold_record_count_sufficient(self, gold_df):
        """Gold output must have >= 400 records (440 total minus small expected skips)."""
        assert len(gold_df) >= 400, (
            f"Gold output has only {len(gold_df)} records; expected >= 400."
        )


class TestDuplicatePrevention:
    """Verifies that re-processing the same records does not create duplicates."""

    def test_duplicate_prevention_in_engine(self, gold_df):
        """
        Simulate re-processing: existing record_ids must be in the gold dedup set,
        preventing any addition of a second copy.
        """
        from alpha_engine.sentiment.engine import SentimentProcessingEngine
        engine = SentimentProcessingEngine()
        existing = engine.load_existing_gold_hashes()

        # Every record in gold_df must appear in the loaded hash set
        gold_ids = set(gold_df["record_id"].tolist())
        missing_from_cache = gold_ids - existing
        assert not missing_from_cache, (
            f"{len(missing_from_cache)} gold record_ids not found in dedup hash set."
        )


class TestTickerAndDatePreservation:
    """Verifies ticker and actionable_date fields are propagated through the pipeline."""

    def test_ticker_and_actionable_date_preserved(self, gold_df):
        """Every row must carry a non-empty ticker and a non-null actionable_date."""
        missing_ticker = gold_df["ticker"].isna().sum()
        missing_date = gold_df["actionable_date"].isna().sum()

        assert missing_ticker == 0, (
            f"{missing_ticker} rows missing ticker in Gold output."
        )
        assert missing_date == 0, (
            f"{missing_date} rows missing actionable_date in Gold output."
        )

    def test_known_tickers_present(self, gold_df):
        """At least some expected development tickers must appear in Gold output."""
        expected_tickers = {"AAPL", "MSFT", "JPM", "XOM"}
        found_tickers = set(gold_df["ticker"].unique())
        overlap = expected_tickers & found_tickers
        assert len(overlap) >= 2, (
            f"Expected at least 2 development tickers in Gold output; "
            f"found: {overlap}"
        )
