"""Point-in-Time (PIT) Alignment Engine (Conservative Daily Execution Model).

Ensures that financial textual information (SEC filings, news, disclosures)
becomes visible to daily strategies strictly without look-ahead bias (SRS FR-15).

Daily strategy execution convention (positions taken at the 09:30 America/New_York open):
1. Timestamp with time-of-day precision ("second"):
   - strictly BEFORE 09:30:00 ET on trading day D        -> actionable on D
   - AT or AFTER 09:30:00 ET on D (intraday, close, night) -> next trading session after D
   - weekend / exchange holiday                           -> next trading session
2. Date-only timestamp ("date"), e.g. an archive that records only the publication DATE:
   the publication time is unknown and could be any time that day, so the item is treated as
   end-of-day and becomes actionable on the first trading session strictly AFTER that date.
   (The calendar date is taken as given; it is NOT shifted through a UTC->ET conversion.)
3. Missing or unparseable timestamps -> None (record is rejected; never assigned an early date).
4. Daylight saving (EST/EDT) handled via America/New_York.
5. Dates beyond the verified price calendar are projected with NYSE holiday rules
   (weekends, New Year, MLK, Presidents, Good Friday, Memorial, Juneteenth, Independence,
   Labor, Thanksgiving, Christmas). Early-close days are ordinary sessions here.
"""

import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import List, Optional, Set

import pandas as pd
import pytz
from dateutil.easter import easter

PRECISION_SECOND = "second"
PRECISION_DATE = "date"

# Strings with no time-of-day information, or an exact midnight with or without a UTC marker
# ("2020-05-28", "2020-05-28 00:00:00", "2020-05-28 00:00:00 UTC", "...T00:00:00Z", "+00:00").
# An exact midnight is treated as date-only: a date-level field serialised with a zero time is far
# more likely than a real event at 00:00:00, and the date-only rule is always the more conservative
# choice (it can only make information actionable later, never earlier).
# Example: FNSPID stores ~99% of its timestamps as "YYYY-MM-DD 00:00:00 UTC".
_DATE_ONLY_RE = re.compile(
    r"^\s*\d{4}-\d{2}-\d{2}(?:[ T]00:00(?::00(?:\.0+)?)?(?:\s*(?:UTC|GMT|Z)|\s*[+-]00:?00)?)?\s*$",
    re.IGNORECASE,
)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


# Unscheduled full-day closures (not derivable from rules)
NYSE_SPECIAL_CLOSURES = frozenset({
    date(2018, 12, 5),   # National Day of Mourning, President G.H.W. Bush
    date(2025, 1, 9),    # National Day of Mourning, President Carter
})


@lru_cache(maxsize=64)
def nyse_holidays(year: int) -> frozenset:
    """Full-day NYSE closures for a year (rules in force 2019 onward + known special closures)."""
    h = {d for d in NYSE_SPECIAL_CLOSURES if d.year == year}
    ny = date(year, 1, 1)
    if ny.weekday() == 6:
        h.add(ny + timedelta(days=1))
    elif ny.weekday() != 5:  # NYSE does not close the preceding Friday when Jan 1 is a Saturday
        h.add(ny)
    h.add(_nth_weekday(year, 1, 0, 3))                 # MLK Day
    h.add(_nth_weekday(year, 2, 0, 3))                 # Presidents' Day
    h.add(easter(year) - timedelta(days=2))            # Good Friday
    h.add(_last_weekday(year, 5, 0))                   # Memorial Day
    if year >= 2022:
        h.add(_observed(date(year, 6, 19)))            # Juneteenth
    h.add(_observed(date(year, 7, 4)))                 # Independence Day
    h.add(_nth_weekday(year, 9, 0, 1))                 # Labor Day
    h.add(_nth_weekday(year, 11, 3, 4))                # Thanksgiving
    h.add(_observed(date(year, 12, 25)))               # Christmas
    return frozenset(h)


def is_nyse_session(d: date) -> bool:
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


def detect_timestamp_precision(raw: Optional[str]) -> Optional[str]:
    """Classifies a raw source timestamp string as 'date' or 'second' precision."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    s = str(raw).strip()
    if not s:
        return None
    return PRECISION_DATE if _DATE_ONLY_RE.match(s) else PRECISION_SECOND


class PointInTimeAligner:
    """Calculates strict conservative point-in-time actionable trading dates."""

    EASTERN_TZ = pytz.timezone("America/New_York")
    UTC_TZ = pytz.utc

    def __init__(self, trading_calendar_dates: Optional[List[str]] = None):
        self.trading_dates_list: List[str] = sorted(set(trading_calendar_dates)) if trading_calendar_dates else []
        self.trading_dates_set: Set[str] = set(self.trading_dates_list)

    def parse_to_utc_datetime(self, timestamp_str: str) -> Optional[datetime]:
        """Parses various timestamp formats into a UTC-aware datetime. None for missing/unparseable.

        Naive strings are interpreted as UTC (date-only strings become 00:00 UTC of that date;
        use ``detect_timestamp_precision`` to route those through the date-only rule).
        """
        if timestamp_str is None or (isinstance(timestamp_str, float) and pd.isna(timestamp_str)):
            return None
        s = str(timestamp_str).strip()
        if not s:
            return None
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = pd.to_datetime(s)
            if pd.isna(dt):
                return None
            dt = dt.tz_localize(self.UTC_TZ) if dt.tzinfo is None else dt.tz_convert(self.UTC_TZ)
            return dt.to_pydatetime()
        except Exception:
            return None

    @staticmethod
    def _next_session_after(day_str: str, trading_days: List[str]) -> str:
        """First trading session strictly after ``day_str`` (calendar first, NYSE rules beyond it)."""
        if trading_days and trading_days[0] <= day_str < trading_days[-1]:
            for d in trading_days:  # sorted list; small (≈2k) so a scan is fine
                if d > day_str:
                    return d
        # Outside the verified calendar (before its start or at/after its end): NYSE rules.
        nd = date.fromisoformat(day_str) + timedelta(days=1)
        while not is_nyse_session(nd):
            nd += timedelta(days=1)
        return nd.isoformat()

    def _is_session(self, day_str: str, trading_days: List[str], trading_set: Set[str]) -> bool:
        if trading_days and trading_days[0] <= day_str <= trading_days[-1]:
            return day_str in trading_set
        return is_nyse_session(date.fromisoformat(day_str))

    def calculate_actionable_trading_date(
        self,
        event_utc: Optional[datetime],
        valid_trading_days_sorted: Optional[List[str]] = None,
        timestamp_precision: str = PRECISION_SECOND,
    ) -> Optional[str]:
        """First daily trading session at whose 09:30 ET open the information was public."""
        if event_utc is None:
            return None

        trading_days = list(valid_trading_days_sorted) if valid_trading_days_sorted else self.trading_dates_list
        trading_set = set(trading_days) if valid_trading_days_sorted else self.trading_dates_set

        if timestamp_precision == PRECISION_DATE:
            # Calendar date as recorded by the source; publication time unknown -> end of day.
            pub_date = event_utc.strftime("%Y-%m-%d")
            return self._next_session_after(pub_date, trading_days)

        event_eastern = event_utc.astimezone(self.EASTERN_TZ)
        event_date_str = event_eastern.strftime("%Y-%m-%d")
        open_cutoff = event_eastern.replace(hour=9, minute=30, second=0, microsecond=0)

        if event_eastern < open_cutoff and self._is_session(event_date_str, trading_days, trading_set):
            return event_date_str
        return self._next_session_after(event_date_str, trading_days)
