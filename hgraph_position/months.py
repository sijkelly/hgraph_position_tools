"""Delivery months (pure)."""

from datetime import date

__all__ = ("months_from",)

_MONTHS = 12


def months_from(day: date, count: int = _MONTHS) -> list[str]:
    """Return the month of a day and those after it, as ``2027-01``."""
    first = day.year * 12 + day.month - 1
    return [f"{each // 12:04d}-{each % 12 + 1:02d}" for each in range(first, first + count)]
