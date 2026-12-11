"""Unit tests for Phase 2 data ingestion connectors using isolated fixtures."""

import json
from pathlib import Path
import pytest
import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.ingestion.sec_edgar import SecEdgarIngestor
from alpha_engine.ingestion.market_prices import MarketPriceIngestor
from alpha_engine.ingestion.financial_news import FinancialNewsIngestor
from alpha_engine.ingestion.reddit_discourse import RedditIngestor
from alpha_engine.utils.rate_limiter import RateLimiter


def test_rate_limiter_timing():
    limiter = RateLimiter(max_per_second=10.0)
    assert limiter.min_interval == pytest.approx(0.1, rel=1e-2)


def test_sec_edgar_ticker_mapping():
    config = AppConfig.load()
    ingestor = SecEdgarIngestor(config=config)
    mapping = ingestor.get_ticker_to_cik_map()
    assert isinstance(mapping, dict)
    assert "AAPL" in mapping
    assert mapping["AAPL"] == "0000320193"
    assert mapping["MSFT"] == "0000789019"
    assert mapping["XOM"] == "0000034088"
    assert mapping["JPM"] == "0000019617"


def test_bronze_market_price_parquet_validity():
    config = AppConfig.load()
    aapl_parquet = config.storage.bronze_path / "market_prices" / "AAPL_daily_prices.parquet"
    assert aapl_parquet.exists()

    df = pd.read_parquet(aapl_parquet)
    assert not df.empty
    assert "open" in df.columns
    assert "close" in df.columns
    assert "adj_close" in df.columns
    assert "volume" in df.columns
    assert "period_tag" in df.columns
    assert "content_hash" in df.columns
    assert df["ticker"].iloc[0] == "AAPL"
    
    # Verify period tags
    assert "historical_research_2019_2025" in set(df["period_tag"])
    assert "extended_2026" in set(df["period_tag"])
    # Invariants instead of a hard-coded row count: unique sessions, full research period present
    assert df["date"].is_unique
    research = df[df["period_tag"] == "historical_research_2019_2025"]
    assert research["date"].min().strftime("%Y-%m-%d") <= "2019-01-02"
    assert research["date"].max().strftime("%Y-%m-%d") >= "2025-12-30"
    # Ensure zero nulls in essential price fields
    assert df[["open", "high", "low", "close", "volume"]].isnull().sum().sum() == 0


def test_bronze_sec_filings_schema():
    config = AppConfig.load()
    aapl_file = config.storage.bronze_path / "sec_edgar" / "AAPL_filings.json"
    assert aapl_file.exists()

    data = json.loads(aapl_file.read_text(encoding="utf-8"))
    assert data["ticker"] == "AAPL"
    assert data.get("total_records", data.get("record_count", 0)) > 0
    assert "historical_2019_2025_records" in data
    assert "extended_2026_records" in data
    sample = data["filings"][0]
    for required_key in ["accession_number", "form", "filing_date", "acceptance_datetime", "period_tag", "document_nature", "content_hash"]:
        assert required_key in sample


def test_bronze_financial_news_schema():
    config = AppConfig.load()
    aapl_news_file = config.storage.bronze_path / "financial_news" / "AAPL_news.json"
    assert aapl_news_file.exists()

    data = json.loads(aapl_news_file.read_text(encoding="utf-8"))
    assert data["ticker"] == "AAPL"
    assert data["record_count"] > 0
    sample = data["news"][0]
    for required_key in ["headline", "publisher", "publication_timestamp", "document_url", "content_hash"]:
        assert required_key in sample


def test_reddit_ingestor_graceful_handling():
    config = AppConfig.load()
    ingestor = RedditIngestor(config=config)
    res = ingestor.ingest_subreddit_discussions("AAPL")
    assert isinstance(res, list)
