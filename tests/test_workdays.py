from datetime import date

import pytest

from app.estimate.workdays import add_work_days, is_work_day


def test_weekend_is_not_a_work_day():
    assert not is_work_day(date(2026, 12, 5), "SE")  # Saturday
    assert not is_work_day(date(2026, 12, 6), "NO")  # Sunday
    assert is_work_day(date(2026, 12, 7), "SE")  # Monday


@pytest.mark.parametrize(
    ("day", "country"),
    [
        (date(2026, 5, 14), "SE"),  # Kristi himmelsfärdsdag
        (date(2026, 6, 19), "SE"),  # Midsommarafton (eve, added by hand)
        (date(2026, 12, 24), "SE"),  # Julafton (eve, added by hand)
        (date(2026, 12, 31), "SE"),  # Nyårsafton (eve, added by hand)
        (date(2026, 4, 2), "NO"),  # Skjærtorsdag
        (date(2026, 5, 25), "NO"),  # Andre pinsedag
        (date(2026, 12, 24), "NO"),  # Julaften
    ],
)
def test_public_holidays_and_eves_are_not_work_days(day, country):
    assert not is_work_day(day, country)


def test_country_specific_holidays():
    assert is_work_day(date(2026, 4, 2), "SE")  # Skjærtorsdag is only a holiday in Norway
    assert is_work_day(date(2026, 1, 6), "NO")  # Trettondedag jul is only a holiday in Sweden


def test_add_five_work_days_in_a_normal_week():
    assert add_work_days(date(2026, 11, 30), 5, "SE") == date(2026, 12, 7)  # Mon -> next Mon


def test_add_work_days_from_a_weekend():
    assert add_work_days(date(2026, 12, 5), 5, "SE") == date(2026, 12, 11)  # Sat -> Fri


def test_holiday_week_is_longer():
    # Mon 21 Dec 2026 + 5 work days in Sweden skips 24 and 25 Dec -> Wed 30 Dec.
    assert add_work_days(date(2026, 12, 21), 5, "SE") == date(2026, 12, 30)
    # Mon 28 Dec + 5 skips 31 Dec, 1 Jan and 6 Jan (across the year end) -> Thu 7 Jan 2027.
    assert add_work_days(date(2026, 12, 28), 5, "SE") == date(2027, 1, 7)


def test_zero_work_days_is_the_same_day():
    assert add_work_days(date(2026, 12, 5), 0, "NO") == date(2026, 12, 5)


def test_negative_work_days_and_unknown_country_are_rejected():
    with pytest.raises(ValueError):
        add_work_days(date(2026, 12, 1), -1, "SE")
    with pytest.raises(ValueError):
        is_work_day(date(2026, 12, 1), "DK")
