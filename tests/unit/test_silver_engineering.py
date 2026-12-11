"""Comprehensive edge-case unit tests for Point-in-Time (PIT) alignment and Silver engineering."""

from datetime import datetime
import pandas as pd
import pytest
import pytz

from alpha_engine.config.settings import AppConfig
from alpha_engine.engineering.entity_mapper import EntityMapper, DEVELOPMENT_ENTITIES
from alpha_engine.engineering.pit_aligner import PointInTimeAligner


@pytest.fixture
def sample_trading_calendar():
    """Exchange trading calendar fixture containing a standard week, holiday, and weekend."""
    return [
        "2026-11-16",  # Monday
        "2026-11-17",  # Tuesday
        "2026-11-18",  # Wednesday
        "2026-11-19",  # Thursday
        "2026-11-20",  # Friday
        # 2026-11-21 Saturday (Non-trading)
        # 2026-11-22 Sunday (Non-trading)
        "2026-11-23",  # Monday
        "2026-11-24",  # Tuesday
        "2026-11-25",  # Wednesday
        # 2026-11-26 Thanksgiving Day (Exchange Holiday - Closed)
        "2026-11-27",  # Black Friday (Half day)
        "2026-11-30",  # Monday
    ]


def test_pit_strictly_before_market_open(sample_trading_calendar):
    """Event at 08:00 Eastern (13:00 UTC) on Tuesday -> actionable same day (2026-11-17)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    dt_utc = datetime(2026, 11, 17, 13, 0, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-17"


def test_pit_exactly_at_market_open(sample_trading_calendar):
    """Event at exactly 09:30:00 Eastern (14:30:00 UTC) on Tuesday -> actionable next session (2026-11-18)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    dt_utc = datetime(2026, 11, 17, 14, 30, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-18"


def test_pit_during_market_hours(sample_trading_calendar):
    """Event at 11:45 Eastern (16:45 UTC) on Tuesday -> actionable next session (2026-11-18)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    dt_utc = datetime(2026, 11, 17, 16, 45, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-18"


def test_pit_exactly_at_market_close(sample_trading_calendar):
    """Event at exactly 16:00:00 Eastern (21:00:00 UTC) on Tuesday -> actionable next session (2026-11-18)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    dt_utc = datetime(2026, 11, 17, 21, 0, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-18"


def test_pit_after_market_close(sample_trading_calendar):
    """Event at 18:30 Eastern (23:30 UTC) on Tuesday -> actionable next session (2026-11-18)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    dt_utc = datetime(2026, 11, 17, 23, 30, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-18"


def test_pit_friday_after_market_close(sample_trading_calendar):
    """Event on Friday at 17:00 Eastern (22:00 UTC) -> actionable Monday (2026-11-23)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    dt_utc = datetime(2026, 11, 20, 22, 0, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-23"


def test_pit_saturday_and_sunday(sample_trading_calendar):
    """Events on Saturday and Sunday -> actionable Monday (2026-11-23)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    
    # Saturday noon UTC
    dt_sat = datetime(2026, 11, 21, 12, 0, 0, tzinfo=pytz.utc)
    assert aligner.calculate_actionable_trading_date(dt_sat) == "2026-11-23"

    # Sunday 20:00 UTC
    dt_sun = datetime(2026, 11, 22, 20, 0, 0, tzinfo=pytz.utc)
    assert aligner.calculate_actionable_trading_date(dt_sun) == "2026-11-23"


def test_pit_exchange_holiday(sample_trading_calendar):
    """Event on Wednesday evening (before Thanksgiving) -> actionable Friday 2026-11-27 (skipping holiday)."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)
    # Wednesday 2026-11-25 at 18:00 Eastern -> next trading day in calendar is 2026-11-27
    dt_utc = datetime(2026, 11, 25, 23, 0, 0, tzinfo=pytz.utc)
    actionable = aligner.calculate_actionable_trading_date(dt_utc)
    assert actionable == "2026-11-27"


def test_pit_daylight_saving_transitions(sample_trading_calendar):
    """Verifies that both EDT (UTC-4) and EST (UTC-5) properly map to America/New_York."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)

    # Summer EDT (UTC-4): 2026-07-15 at 13:00 UTC is 09:00 EDT (strictly before 09:30 open)
    dt_edt = datetime(2026, 7, 15, 13, 0, 0, tzinfo=pytz.utc)
    parsed_edt = aligner.parse_to_utc_datetime("2026-07-15T13:00:00.000Z")
    eastern_edt = parsed_edt.astimezone(aligner.EASTERN_TZ)
    assert eastern_edt.hour == 9
    assert eastern_edt.minute == 0
    assert eastern_edt.tzname() == "EDT"

    # Winter EST (UTC-5): 2026-12-15 at 14:00 UTC is 09:00 EST (strictly before 09:30 open)
    dt_est = datetime(2026, 12, 15, 14, 0, 0, tzinfo=pytz.utc)
    parsed_est = aligner.parse_to_utc_datetime("2026-12-15T14:00:00.000Z")
    eastern_est = parsed_est.astimezone(aligner.EASTERN_TZ)
    assert eastern_est.hour == 9
    assert eastern_est.minute == 0
    assert eastern_est.tzname() == "EST"


def test_pit_missing_or_ambiguous_timestamps(sample_trading_calendar):
    """Missing or ambiguous publication timestamps must return None, never an artificially early date."""
    aligner = PointInTimeAligner(trading_calendar_dates=sample_trading_calendar)

    assert aligner.parse_to_utc_datetime(None) is None
    assert aligner.parse_to_utc_datetime("") is None
    assert aligner.parse_to_utc_datetime("invalid-string") is None

    assert aligner.calculate_actionable_trading_date(None) is None


def test_bronze_immutability():
    config = AppConfig.load()
    bronze_prices = config.storage.bronze_path / "market_prices" / "AAPL_daily_prices.parquet"
    bronze_sec = config.storage.bronze_path / "sec_edgar" / "AAPL_filings.json"
    bronze_news = config.storage.bronze_path / "financial_news" / "AAPL_news.json"

    assert bronze_prices.exists()
    assert bronze_sec.exists()
    assert bronze_news.exists()


def test_silver_parquet_tables_validity():
    config = AppConfig.load()
    silver_prices = config.storage.silver_path / "silver_market_prices.parquet"
    silver_sec = config.storage.silver_path / "silver_sec_filings.parquet"
    silver_news = config.storage.silver_path / "silver_financial_news.parquet"

    assert silver_prices.exists()
    assert silver_sec.exists()
    assert silver_news.exists()

    df_p = pd.read_parquet(silver_prices)
    df_s = pd.read_parquet(silver_sec)
    df_n = pd.read_parquet(silver_news)

    # Invariants (not hard-coded counts, which break on legitimate re-ingestion)
    assert not df_p.duplicated(subset=["ticker", "trading_date"]).any()
    assert set(df_p["ticker"]) == set(config.universe.tickers) | {config.universe.benchmark}
    assert df_p.groupby("ticker").size().nunique() == 1  # every symbol on the same calendar
    assert not df_s["accession_number"].duplicated().any()
    assert not df_n["silver_hash"].duplicated().any()
    assert len(df_s) > 0 and len(df_n) > 0

    # Verify no null actionable_trading_date in valid text tables
    assert df_s["actionable_trading_date"].isnull().sum() == 0
    assert df_n["actionable_trading_date"].isnull().sum() == 0

    # Verify period tags
    for df in [df_p, df_s, df_n]:
        tags = set(df["period_tag"].unique())
        assert "historical_research_2019_2025" in tags
        assert "extended_2026" in tags
