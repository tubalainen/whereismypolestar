"""Work-day arithmetic for Sweden and Norway: weekends and public holidays are not work days."""

from datetime import date, timedelta
from functools import cache

import holidays

SUPPORTED_COUNTRIES = ("SE", "NO")


def _midsummer_eve(year: int) -> date:
    """Midsommarafton: the Friday between 19 and 25 June."""
    d = date(year, 6, 19)
    return d + timedelta(days=(4 - d.weekday()) % 7)


@cache
def _days_off(country: str, year: int) -> frozenset[date]:
    if country not in SUPPORTED_COUNTRIES:
        raise ValueError(f"Unsupported country: {country}")
    days = set(holidays.country_holidays(country, years=year))
    # Eves that are not legal holidays but on which dealers are closed (assumed, see
    # docs/shipping-research.md section 4).
    days |= {date(year, 12, 24), date(year, 12, 31)}
    if country == "SE":
        days.add(_midsummer_eve(year))
    return frozenset(days)


def is_work_day(day: date, country: str) -> bool:
    return day.weekday() < 5 and day not in _days_off(country, day.year)


def add_work_days(start: date, work_days: int, country: str) -> date:
    """The date after `work_days` full work days, counting from the day after `start`."""
    if work_days < 0:
        raise ValueError("work_days must be zero or more")
    day = start
    remaining = work_days
    while remaining:
        day += timedelta(days=1)
        if is_work_day(day, country):
            remaining -= 1
    return day
