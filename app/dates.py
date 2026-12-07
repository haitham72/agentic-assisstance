"""DateRange union and resolver (the only place period definitions live).

resolve(range, as_of_date) -> (start, end_exclusive, label). Ranges are half-open
[start, end); None means an open bound (all_time). Pure Python, no clock access.

Time semantics
- as_of is frozen at 2026-12-07 23:59:59 Asia/Dubai for the benchmark; the dataset seeds no later
  events. All stored times are Dubai-local text, so calendar dates need no conversion.
- "this year/month" = calendar period up to and including as_of (end = as_of + 1 day);
  "last year/month" = the entire preceding calendar period.
- "This year vs last year" defaults to comparable year-to-date vs prior year-to-date; a full prior
  year only when asked explicitly (comparisons are not in QuerySpec v1 yet).
- Five years = 2021-12-08 through 2026-12-07 inclusive; the first and last calendar years are partial
  and should be labelled so.
- The resolved start/end are always shown in the answer so the user sees the dates actually used.
- Future periods are valid (zero recorded amounts, explicitly in the future); never forecast.
"""
import calendar
from datetime import date, timedelta
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

PRESETS = ("today", "yesterday", "this_month", "last_month", "this_year", "last_year", "all_time")


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Preset(_Base):
    mode: Literal["preset"]
    preset: Literal["today", "yesterday", "this_month", "last_month", "this_year", "last_year", "all_time"]


class Relative(_Base):
    mode: Literal["relative"]
    amount: int = Field(ge=1, le=3650)
    unit: Literal["days", "weeks", "months", "years"]
    alignment: Literal["rolling", "completed"]


class CalendarMonth(_Base):
    mode: Literal["calendar_month"]
    month: int = Field(ge=1, le=12)
    year: Optional[int] = Field(default=None, ge=1900, le=2200)


class CalendarYear(_Base):
    mode: Literal["calendar_year"]
    year: int = Field(ge=1900, le=2200)


class Absolute(BaseModel):
    # dates arrive as ISO strings from JSON, so this one is not strict
    model_config = ConfigDict(extra="forbid")
    mode: Literal["absolute"]
    start: date
    end: date  # exclusive

    @model_validator(mode="after")
    def _order(self):
        if not self.start < self.end:
            raise ValueError("start must be before end (end is exclusive)")
        return self


DateRange = Annotated[Union[Preset, Relative, CalendarMonth, CalendarYear, Absolute],
                      Field(discriminator="mode")]


def add_months(d: date, n: int) -> date:
    """Calendar arithmetic; the day is clamped to the target month's length."""
    idx = d.year * 12 + (d.month - 1) + n
    y, m = divmod(idx, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def _shift(d: date, n: int, unit: str) -> date:
    if unit == "days":
        return d + timedelta(days=n)
    if unit == "weeks":
        return d + timedelta(weeks=n)
    if unit == "months":
        return add_months(d, n)
    return add_months(d, 12 * n)


def _unit_start(d: date, unit: str) -> date:
    """Start of the unit containing d (weeks start on Monday)."""
    if unit == "days":
        return d
    if unit == "weeks":
        return d - timedelta(days=d.weekday())
    if unit == "months":
        return d.replace(day=1)
    return date(d.year, 1, 1)


def _label(name: str, start, end) -> str:
    if start is None:
        return name
    return f"{name} ({start.isoformat()} to {(end - timedelta(days=1)).isoformat()})"


def resolve(r, as_of_date: date):
    """Return (start, end_exclusive, label) for a DateRange relative to as_of_date."""
    if isinstance(as_of_date, str):
        as_of_date = date.fromisoformat(as_of_date)
    tomorrow = as_of_date + timedelta(days=1)
    if isinstance(r, Preset):
        p = r.preset
        month1 = as_of_date.replace(day=1)
        if p == "today":        s, e = as_of_date, tomorrow
        elif p == "yesterday":  s, e = as_of_date - timedelta(days=1), as_of_date
        elif p == "this_month": s, e = month1, tomorrow
        elif p == "last_month": s, e = add_months(month1, -1), month1
        elif p == "this_year":  s, e = date(as_of_date.year, 1, 1), tomorrow
        elif p == "last_year":  s, e = date(as_of_date.year - 1, 1, 1), date(as_of_date.year, 1, 1)
        else:                   s, e = None, None
        return s, e, _label(p.replace("_", " "), s, e)
    if isinstance(r, Relative):
        end = tomorrow if r.alignment == "rolling" else _unit_start(as_of_date, r.unit)
        start = _shift(end, -r.amount, r.unit)
        return start, end, _label(f"{r.alignment} {r.amount} {r.unit}", start, end)
    if isinstance(r, CalendarMonth):
        year = r.year
        if year is None:   # most recent occurrence that ended before as_of's month
            year = as_of_date.year if r.month < as_of_date.month else as_of_date.year - 1
        start = date(year, r.month, 1)
        end = add_months(start, 1)
        return start, end, _label(start.strftime("%B %Y"), start, end)
    if isinstance(r, CalendarYear):
        start, end = date(r.year, 1, 1), date(r.year + 1, 1, 1)
        return start, end, _label(str(r.year), start, end)
    if isinstance(r, Absolute):
        return r.start, r.end, _label("custom range", r.start, r.end)
    raise TypeError(f"not a DateRange: {r!r}")


def comparison_window(r, as_of_date, kind: str):
    """(start, end_exclusive, label) of the window to compare r against, or ValueError.

    same_period_last_year: both ends shifted 12 months back, so this_year is compared with the
      comparable year-to-date window last year (2026-01-01..2026-12-08 vs 2025-01-01..2025-12-08).
    previous_period: the window one unit earlier. this_month/last_month/calendar_month shift one
      month (so month-to-date is compared with the equal elapsed part of the prior month),
      years shift one year, relative N units shift N units, today/yesterday one day, absolute
      ranges shift by their own length.
    """
    if isinstance(as_of_date, str):
        as_of_date = date.fromisoformat(as_of_date)
    start, end, _ = resolve(r, as_of_date)
    if start is None:
        raise ValueError("cannot compare an all_time period")
    if kind == "same_period_last_year":
        s, e = _shift(start, -1, "years"), _shift(end, -1, "years")
        name = "same period last year"
    elif kind == "previous_period":
        if isinstance(r, Preset):
            unit, n = {"today": ("days", 1), "yesterday": ("days", 1), "this_month": ("months", 1),
                       "last_month": ("months", 1), "this_year": ("years", 1), "last_year": ("years", 1)}[r.preset]
        elif isinstance(r, Relative):
            unit, n = r.unit, r.amount
        elif isinstance(r, CalendarMonth):
            unit, n = "months", 1
        elif isinstance(r, CalendarYear):
            unit, n = "years", 1
        else:
            unit, n = "days", (end - start).days
        s, e = _shift(start, -n, unit), _shift(end, -n, unit)
        name = "previous period"
    else:
        raise ValueError(f"unknown comparison {kind!r}")
    return s, e, _label(name, s, e)
