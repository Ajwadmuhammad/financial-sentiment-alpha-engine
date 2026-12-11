"""Phase 4R tests: config windows, coordinator wiring, and multi-version Silver cleaning on fixtures."""

import json

import pandas as pd
import pytest

from alpha_engine.config.settings import AppConfig, LoggingConfig, StorageConfig
from alpha_engine.engineering.cleaner import SilverDataCleaner
from alpha_engine.ingestion.coordinator import IngestionCoordinator


# --------------------------------------------------------------------- config
def test_research_and_evaluation_windows():
    cfg = AppConfig.load()
    assert cfg.universe.research_period.start_date == "2019-01-01"
    assert cfg.universe.research_period.end_date == "2025-12-31"
    ev = cfg.evaluation
    assert ev.in_sample.end_date < ev.out_of_sample.start_date
    assert ev.out_of_sample.end_date < ev.final_holdout.start_date
    assert ev.horizons_trading_days == [1, 3, 5, 10]
    assert isinstance(ev.seed, int)


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SEC_USER_AGENT", "Test Agent test@example.edu")
    cfg = AppConfig.load()
    assert cfg.storage.data_root == tmp_path
    assert cfg.sec.user_agent == "Test Agent test@example.edu"


def test_sec_requires_user_agent(monkeypatch, tmp_path):
    from alpha_engine.ingestion.sec_edgar import SecEdgarIngestor
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    cfg = AppConfig(storage=StorageConfig(data_root=tmp_path), logging=LoggingConfig(file_logging=False))
    with pytest.raises(RuntimeError, match="SEC_USER_AGENT"):
        SecEdgarIngestor(cfg)._headers()


# ---------------------------------------------------------------- coordinator
class _Fake:
    def __init__(self):
        self.calls = []

    def run(self, tickers, download=True):
        self.calls.append((tuple(tickers), download))
        return {t: {"filings": 1} for t in tickers}

    def has_credentials(self):
        return False


def test_coordinator_runs_full_sec_ingestor_and_reports_status(tmp_path):
    cfg = AppConfig(storage=StorageConfig(data_root=tmp_path), logging=LoggingConfig(file_logging=False))
    coord = IngestionCoordinator(cfg)
    fake = _Fake()
    coord.sec_ingestor = fake
    coord.reddit_ingestor = fake
    res = coord.run_development_ingestion(tickers=["AAPL"], sources=["sec", "reddit"])
    assert fake.calls == [(("AAPL",), True)]
    assert res["sec_filings"] == {"AAPL": {"filings": 1}}
    assert res["source_status"]["sec_filings"] == "ok"
    assert res["source_status"]["reddit"].startswith("unavailable")
    assert res["source_status"]["earnings_call_transcripts"].startswith("unavailable")


def test_coordinator_reports_missing_sec_user_agent(tmp_path, monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    cfg = AppConfig(storage=StorageConfig(data_root=tmp_path), logging=LoggingConfig(file_logging=False))
    res = IngestionCoordinator(cfg).run_development_ingestion(tickers=["AAPL"], sources=["sec"])
    assert res["source_status"]["sec_filings"].startswith("unavailable")


# -------------------------------------------------------------- silver (fixtures)
def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


@pytest.fixture
def fixture_root(tmp_path):
    b = tmp_path / "bronze"
    spy = pd.DataFrame({
        "date": pd.to_datetime(["2020-05-27", "2020-05-28", "2020-05-29", "2020-06-01"], utc=True),
        "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "adj_close": 1.0, "volume": 10,
        "ticker": "SPY", "period_tag": "historical_research_2019_2025",
    })
    (b / "market_prices").mkdir(parents=True)
    spy.to_parquet(b / "market_prices" / "SPY_daily_prices.parquet", index=False)
    # Later snapshot revises one close price
    spy2 = spy.copy()
    spy2.loc[0, "close"] = 2.0
    spy2.to_parquet(b / "market_prices" / "SPY_daily_prices.20261126T000000Z.parquet", index=False)

    archive_item = {"source": "Ashraq_Financial_News_Archive", "ticker": "AAPL", "headline": "Apple ships new iPhone",
                    "publisher": "Zacks", "publication_timestamp": "2020-05-28 00:00:00",
                    "publication_raw": "2020-05-28 00:00:00", "document_url": "u1"}
    rss_item = {"source": "Yahoo_Finance_RSS", "ticker": "AAPL", "headline": "Apple stock rises pre-market",
                "publisher": None, "publication_timestamp": "2020-05-28 12:00:00 UTC",
                "publication_raw": "Thu, 28 May 2020 12:00:00 +0000", "document_url": "u2"}
    _write(b / "financial_news" / "AAPL_news.json", {"ticker": "AAPL", "news": [archive_item]})
    _write(b / "financial_news" / "AAPL_news.20261126T000000Z.json", {"ticker": "AAPL", "news": [archive_item, rss_item]})

    filing = {"accession_number": "0000320193-20-000001", "form": "10-Q", "filing_date": "2020-05-01",
              "acceptance_datetime": "2020-05-01T20:30:00.000Z", "primary_doc_description": "10-Q"}
    _write(b / "sec_edgar" / "AAPL_filings.json", {"ticker": "AAPL", "filings": [filing]})
    _write(b / "sec_edgar" / "AAPL_filings.20261126T000000Z.json",
           {"ticker": "AAPL", "filings": [dict(filing, primary_doc_description="FORM 10-Q")]})
    cfg = AppConfig(storage=StorageConfig(data_root=tmp_path), logging=LoggingConfig(file_logging=False))
    return SilverDataCleaner(cfg)


def test_news_snapshots_unioned_and_deduplicated(fixture_root):
    df, m = fixture_root.process_financial_news()
    assert m["bronze_records"] == 3 and m["duplicates_removed"] == 1 and len(df) == 2
    arch = df[df.source == "Ashraq_Financial_News_Archive"].iloc[0]
    assert arch.timestamp_precision == "date"
    assert arch.actionable_trading_date == "2020-05-29"  # not the publication date itself
    rss = df[df.source == "Yahoo_Finance_RSS"].iloc[0]
    assert rss.timestamp_precision == "second"
    assert rss.actionable_trading_date == "2020-05-28"  # 08:00 ET, before the open


def test_sec_latest_snapshot_wins(fixture_root):
    df, m = fixture_root.process_sec_filings()
    assert len(df) == 1 and m["duplicates_removed"] == 1
    assert df.iloc[0].primary_doc_description == "FORM 10-Q"
    assert df.iloc[0].actionable_trading_date == "2020-05-04"  # Fri 16:30 ET -> Monday


def test_prices_latest_snapshot_wins(fixture_root):
    df, m = fixture_root.process_market_prices()
    assert len(df) == 4 and m["duplicates_removed"] == 4
    assert df.sort_values("date").iloc[0].close == 2.0


def test_cross_source_duplicate_keeps_precise_timestamp(fixture_root, tmp_path):
    """Same story in the date-only archive and in FNSPID (precise): the precise copy wins."""
    fn = {"source": "FNSPID", "ticker": "AAPL", "headline": "Apple ships new iPhone", "publisher": "Benzinga",
          "publication_timestamp": "2020-05-28 13:05:00 UTC", "publication_raw": "2020-05-28 13:05:00 UTC",
          "document_url": "u3", "article_text": "Body text.", "licence": "CC BY-NC 4.0"}
    _write(tmp_path / "bronze" / "financial_news" / "AAPL_news.20261127T000000Z.json",
           {"ticker": "AAPL", "licence": "CC BY-NC 4.0", "news": [fn]})
    df, m = fixture_root.process_financial_news()
    story = df[df.headline == "Apple ships new iPhone"]
    assert len(story) == 1
    row = story.iloc[0]
    assert row.source == "FNSPID" and row.timestamp_precision == "second"
    assert row.actionable_trading_date == "2020-05-28"  # 09:05 ET, before the open
    assert row.article_text == "Body text." and row.licence == "CC BY-NC 4.0"
