"""Julian-calendar arithmetic for the Pepys demo diary.

Pepys dated his diary in the Julian (Old Style) calendar, ten days behind the
Gregorian calendar in the 1660s. Python's :class:`datetime.date` is proleptic
Gregorian, so a Julian date cannot be held in one directly. These helpers
convert a Julian (year, month, day) to the ordinal that ``date.toordinal()``
would give the same physical day, and back.

The conversion goes through the Julian Day Number with the usual integer
formulas for the Julian calendar (March-based months, so the leap day falls
last). ``date(1, 1, 1).toordinal() == 1`` is JDN 1,721,426, hence the offset
below. The tests pin it to the two historical calendar switches (Rome 1582,
Britain 1752).
"""

from __future__ import annotations

from typing import Final

_JDN_OF_ORDINAL_ZERO: Final = 1_721_425
_MONTH_DAYS: Final = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def is_julian_leap(year: int) -> bool:
    """Every fourth year is a leap year in the Julian calendar, centuries included."""
    return year % 4 == 0


def julian_month_days(year: int, month: int) -> int:
    if not 1 <= month <= 12:
        raise ValueError(f"month must be in 1..12, got {month}")
    if month == 2 and is_julian_leap(year):
        return 29
    return _MONTH_DAYS[month - 1]


def julian_to_ordinal(year: int, month: int, day: int) -> int:
    """Proleptic-Gregorian ordinal of the Julian date ``year-month-day``.

    Raises ``ValueError`` for a date that does not exist in the Julian
    calendar (e.g. 1661-02-29).
    """
    if not 1 <= day <= julian_month_days(year, month):
        raise ValueError(f"not a Julian date: {year:04d}-{month:02d}-{day:02d}")
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    jdn = day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
    return jdn - _JDN_OF_ORDINAL_ZERO


def julian_from_ordinal(ordinal: int) -> tuple[int, int, int]:
    """Inverse of :func:`julian_to_ordinal`: the Julian (year, month, day)."""
    jdn = ordinal + _JDN_OF_ORDINAL_ZERO
    c = jdn + 32082
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year = d - 4800 + m // 10
    return year, month, day


def julian_weekday(year: int, month: int, day: int) -> int:
    """Weekday of a Julian date, Monday = 0 .. Sunday = 6 (``date.weekday()``)."""
    # Ordinal 1 (0001-01-01, proleptic Gregorian) was a Monday.
    return (julian_to_ordinal(year, month, day) - 1) % 7


def parse_julian_iso(value: str) -> tuple[int, int, int]:
    """Parse ``YYYY-MM-DD`` as a Julian date, validating it."""
    parts = value.split("-")
    if len(parts) != 3:
        raise ValueError(f"expected YYYY-MM-DD, got {value!r}")
    year, month, day = (int(p) for p in parts)
    julian_to_ordinal(year, month, day)  # validates
    return year, month, day
