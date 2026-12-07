from datetime import date

import pytest
from pydantic import TypeAdapter, ValidationError

from app.dates import DateRange, add_months, resolve

TA = TypeAdapter(DateRange)


def R(**kw):
    return TA.validate_python(kw)


def span(r, as_of):
    s, e, _ = resolve(r, as_of)
    return s, e


def last_june(as_of):
    return span(R(mode="calendar_month", month=6), as_of)


def test_last_june_in_january_june_december():
    assert last_june(date(2026, 1, 15)) == (date(2025, 6, 1), date(2025, 7, 1))
    assert last_june(date(2026, 6, 10)) == (date(2025, 6, 1), date(2025, 7, 1))
    assert last_june(date(2026, 12, 7)) == (date(2026, 6, 1), date(2026, 7, 1))


def test_calendar_month_with_year_and_december_rollover():
    assert span(R(mode="calendar_month", month=12, year=2025), date(2026, 12, 7)) == (date(2025, 12, 1), date(2026, 1, 1))


def test_last_5_months_rolling_and_completed():
    a = date(2026, 12, 7)
    assert span(R(mode="relative", amount=5, unit="months", alignment="rolling"), a) == (date(2026, 7, 8), date(2026, 12, 8))
    assert span(R(mode="relative", amount=5, unit="months", alignment="completed"), a) == (date(2026, 7, 1), date(2026, 12, 1))


def test_last_7_completed_months():
    assert span(R(mode="relative", amount=7, unit="months", alignment="completed"), date(2026, 12, 7)) == (date(2026, 5, 1), date(2026, 12, 1))
    assert span(R(mode="relative", amount=7, unit="months", alignment="completed"), date(2026, 3, 7)) == (date(2025, 8, 1), date(2026, 3, 1))


def test_rolling_days_weeks_years():
    a = date(2026, 12, 7)
    assert span(R(mode="relative", amount=30, unit="days", alignment="rolling"), a) == (date(2026, 11, 8), date(2026, 12, 8))
    assert span(R(mode="relative", amount=1, unit="weeks", alignment="rolling"), a) == (date(2026, 12, 1), date(2026, 12, 8))
    assert span(R(mode="relative", amount=12, unit="months", alignment="rolling"), a) == (date(2025, 12, 8), date(2026, 12, 8))
    assert span(R(mode="relative", amount=1, unit="years", alignment="completed"), a) == (date(2025, 1, 1), date(2026, 1, 1))
    # 2026-12-07 is a Monday: the completed week is the previous Mon..Sun
    assert span(R(mode="relative", amount=1, unit="weeks", alignment="completed"), a) == (date(2026, 11, 30), date(2026, 12, 7))


def test_leap_day():
    assert add_months(date(2024, 2, 29), -12) == date(2023, 2, 28)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert span(R(mode="relative", amount=1, unit="years", alignment="rolling"), date(2024, 2, 28)) == (date(2023, 2, 28), date(2024, 2, 29))
    assert span(R(mode="relative", amount=1, unit="years", alignment="rolling"), date(2024, 2, 29)) == (date(2023, 3, 1), date(2024, 3, 1))
    assert span(R(mode="preset", preset="today"), date(2024, 2, 29)) == (date(2024, 2, 29), date(2024, 3, 1))
    assert span(R(mode="preset", preset="last_month"), date(2024, 3, 10)) == (date(2024, 2, 1), date(2024, 3, 1))


def test_year_boundaries():
    jan1 = date(2026, 1, 1)
    assert span(R(mode="preset", preset="this_year"), jan1) == (date(2026, 1, 1), date(2026, 1, 2))
    assert span(R(mode="preset", preset="last_year"), jan1) == (date(2025, 1, 1), date(2026, 1, 1))
    assert span(R(mode="preset", preset="last_month"), jan1) == (date(2025, 12, 1), date(2026, 1, 1))
    assert span(R(mode="preset", preset="yesterday"), jan1) == (date(2025, 12, 31), date(2026, 1, 1))
    dec31 = date(2026, 12, 31)
    assert span(R(mode="preset", preset="this_month"), dec31) == (date(2026, 12, 1), date(2027, 1, 1))
    assert span(R(mode="calendar_year", year=2030), date(2026, 12, 7)) == (date(2030, 1, 1), date(2031, 1, 1))


def test_presets_and_all_time():
    a = date(2026, 12, 7)
    assert span(R(mode="preset", preset="this_year"), a) == (date(2026, 1, 1), date(2026, 12, 8))
    assert span(R(mode="preset", preset="this_month"), a) == (date(2026, 12, 1), date(2026, 12, 8))
    assert span(R(mode="preset", preset="last_month"), a) == (date(2026, 11, 1), date(2026, 12, 1))
    assert span(R(mode="preset", preset="last_year"), a) == (date(2025, 1, 1), date(2026, 1, 1))
    assert span(R(mode="preset", preset="yesterday"), a) == (date(2026, 12, 6), date(2026, 12, 7))
    assert resolve(R(mode="preset", preset="all_time"), a)[:2] == (None, None)


def test_absolute_and_label():
    r = R(mode="absolute", start="2026-01-01", end="2026-02-01")
    s, e, label = resolve(r, date(2026, 12, 7))
    assert (s, e) == (date(2026, 1, 1), date(2026, 2, 1))
    assert "2026-01-31" in label


@pytest.mark.parametrize("bad", [
    dict(mode="preset", preset="next_week"),
    dict(mode="relative", amount=0, unit="days", alignment="rolling"),
    dict(mode="relative", amount=3651, unit="days", alignment="rolling"),
    dict(mode="relative", amount=5, unit="decades", alignment="rolling"),
    dict(mode="relative", amount=5, unit="days", alignment="sliding"),
    dict(mode="calendar_month", month=13),
    dict(mode="calendar_month", month=0),
    dict(mode="calendar_year"),
    dict(mode="absolute", start="2026-02-01", end="2026-02-01"),
    dict(mode="absolute", start="2026-03-01", end="2026-02-01"),
    dict(mode="absolute", start="2026-03-01"),
    dict(mode="quarter", n=1),
    dict(preset="today"),
    dict(mode="preset", preset="today", extra=1),
])
def test_bad_input_rejected(bad):
    with pytest.raises(ValidationError):
        TA.validate_python(bad)


def test_comparison_windows():
    from app.dates import comparison_window
    a = date(2026, 12, 7)
    ty = R(mode="preset", preset="this_year")
    assert comparison_window(ty, a, "same_period_last_year")[:2] == (date(2025, 1, 1), date(2025, 12, 8))
    assert comparison_window(ty, a, "previous_period")[:2] == (date(2025, 1, 1), date(2025, 12, 8))
    tm = R(mode="preset", preset="this_month")
    assert comparison_window(tm, a, "previous_period")[:2] == (date(2026, 11, 1), date(2026, 11, 8))
    assert comparison_window(R(mode="preset", preset="last_month"), a, "previous_period")[:2] == (date(2026, 10, 1), date(2026, 11, 1))
    assert comparison_window(R(mode="relative", amount=30, unit="days", alignment="rolling"), a, "previous_period")[:2] == (date(2026, 10, 9), date(2026, 11, 8))
    assert comparison_window(R(mode="absolute", start="2026-01-01", end="2026-02-01"), a, "previous_period")[:2] == (date(2025, 12, 1), date(2026, 1, 1))
    assert comparison_window(R(mode="calendar_month", month=6), a, "same_period_last_year")[:2] == (date(2025, 6, 1), date(2025, 7, 1))
    with pytest.raises(ValueError):
        comparison_window(R(mode="preset", preset="all_time"), a, "previous_period")
