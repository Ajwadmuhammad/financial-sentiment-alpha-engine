"""Phase 4R tests: date-only timestamp handling and NYSE calendar projection (SRS FR-15, Auditability)."""

from datetime import date, datetime

import pandas as pd
import pytest
import pytz

from alpha_engine.config.settings import AppConfig
from alpha_engine.engineering.pit_aligner import (
    PRECISION_DATE,
    PRECISION_SECOND,
    PointInTimeAligner,
    detect_timestamp_precision,
    is_nyse_session,
    nyse_holidays,
)

CAL = ["2020-05-26", "2020-05-27", "2020-05-28", "2020-05-29", "2020-06-01", "2020-06-02"]


@pytest.mark.parametrize("raw,expected", [
    ("2020-06-02 00:00:00", PRECISION_DATE),
    ("2020-06-02", PRECISION_DATE),
    ("2020-06-02T00:00:00", PRECISION_DATE),
    ("2020-05-28 00:00:00 UTC", PRECISION_DATE),   # FNSPID-style midnight placeholder
    ("2020-05-28T00:00:00Z", PRECISION_DATE),
    ("2020-05-28 00:00:00+00:00", PRECISION_DATE),
    ("2020-06-05 06:30:54 UTC", PRECISION_SECOND),
    ("2020-06-02 14:31:00", PRECISION_SECOND),
    ("2026-11-17T21:20:51.000Z", PRECISION_SECOND),
    ("2026-11-21 04:00:00 UTC", PRECISION_SECOND),
    ("Fri, 21 Nov 2026 04:00:00 +0000", PRECISION_SECOND),
    ("", None),
    (None, None),
])
def test_detect_timestamp_precision(raw, expected):
    assert detect_timestamp_precision(raw) == expected


def test_date_only_is_actionable_next_session_not_same_day():
    """A story dated Thursday 2020-05-28 (time unknown) must not be tradable at that day's open."""
    al = PointInTimeAligner()
    ev = al.parse_to_utc_datetime("2020-05-28 00:00:00")
    assert al.calculate_actionable_trading_date(ev, CAL, timestamp_precision=PRECISION_DATE) == "2020-05-29"
    # The legacy (second-precision) interpretation would have produced the leaking same-day date
    assert al.calculate_actionable_trading_date(ev, CAL, timestamp_precision=PRECISION_SECOND) == "2020-05-28"


def test_date_only_friday_and_weekend_map_to_monday():
    al = PointInTimeAligner()
    for raw in ["2020-05-29", "2020-05-30", "2020-05-31"]:
        ev = al.parse_to_utc_datetime(raw)
        assert al.calculate_actionable_trading_date(ev, CAL, timestamp_precision=PRECISION_DATE) == "2020-06-01"


def test_date_only_never_earlier_than_publication_date():
    al = PointInTimeAligner()
    for raw in ["2020-05-26", "2020-05-27", "2020-06-01"]:
        ev = al.parse_to_utc_datetime(raw)
        act = al.calculate_actionable_trading_date(ev, CAL, timestamp_precision=PRECISION_DATE)
        assert act > raw


def test_projection_beyond_calendar_skips_thanksgiving():
    al = PointInTimeAligner()
    cal = ["2026-11-19", "2026-11-20"]
    # Wednesday 2026-11-25 18:00 ET, beyond the calendar; Thursday is Thanksgiving
    ev = datetime(2026, 11, 25, 23, 0, tzinfo=pytz.utc)
    assert al.calculate_actionable_trading_date(ev, cal) == "2026-11-27"


def test_projection_beyond_calendar_good_friday_and_juneteenth():
    al = PointInTimeAligner()
    cal = ["2026-11-20"]
    # Thursday 2027-03-25 after close -> Good Friday 2027-03-26 closed -> Monday 2027-03-29
    assert al.calculate_actionable_trading_date(datetime(2027, 3, 25, 21, 0, tzinfo=pytz.utc), cal) == "2027-03-29"
    # Juneteenth 2027 is Saturday -> observed Friday 2027-06-18
    assert not is_nyse_session(date(2027, 6, 18))


def test_new_year_on_saturday_does_not_close_previous_friday():
    assert date(2021, 12, 31) not in nyse_holidays(2021)
    assert date(2022, 1, 1).weekday() == 5
    assert is_nyse_session(date(2021, 12, 31))


def test_nyse_rules_match_verified_spy_calendar_2019_2026():
    """Every weekday missing from the SPY calendar is a rule/special holiday and vice versa."""
    silver = AppConfig.load().storage.silver_path / "silver_market_prices.parquet"
    if not silver.exists():
        pytest.skip("Silver prices not built")
    df = pd.read_parquet(silver, columns=["ticker", "trading_date"])
    spy = set(df.loc[df.ticker == "SPY", "trading_date"])
    days = pd.bdate_range(min(spy), max(spy))
    mismatches = [d.date() for d in days if is_nyse_session(d.date()) != (d.strftime("%Y-%m-%d") in spy)]
    assert mismatches == []


def test_silver_news_date_only_rows_are_strictly_after_publication():
    silver = AppConfig.load().storage.silver_path / "silver_financial_news.parquet"
    if not silver.exists():
        pytest.skip("Silver news not built")
    df = pd.read_parquet(silver)
    assert "timestamp_precision" in df.columns
    d = df[df.timestamp_precision == PRECISION_DATE]
    assert (d.actionable_trading_date > d.publication_timestamp_utc.str[:10]).all()
