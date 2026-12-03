"""Heating season defined by start and end (month, day), possibly wrapping the new year."""

from __future__ import annotations

from datetime import date

MonthDay = tuple[int, int]

# Days per month in a leap year, so 29 Feb is a valid season date (it then counts as 28 Feb/1 Mar ordering).
_MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def valid_month_day(value) -> bool:
    """Whether ``value`` is a (month, day) pair that exists in some year."""
    try:
        month, day = value
    except (TypeError, ValueError):
        return False
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (month, day)):
        return False
    return 1 <= month <= 12 and 1 <= day <= _MONTH_DAYS[month - 1]


def in_season(today: date, start: MonthDay, end: MonthDay) -> bool:
    """Whether ``today`` lies within [start, end], both inclusive.

    A season such as 1 Oct - 30 Apr wraps over the new year.
    """
    current = (today.month, today.day)
    if start <= end:
        return start <= current <= end
    return current >= start or current <= end
