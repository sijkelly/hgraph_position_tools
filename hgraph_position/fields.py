"""Reads single values out of a message (pure).  Each says what is wrong in a ``ValueError``."""

import math
from datetime import date
from typing import Any, Mapping

__all__ = ("month", "number", "text")


def text(message: Mapping[str, Any], name: str) -> str:
    value = message.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"It has no {name}")
    return value.strip()


def number(message: Mapping[str, Any], name: str) -> float:
    value = message.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Its {name} is not a number")
    return float(value)


def month(value: str) -> str:
    """Return a month as ``2027-01``."""
    try:
        return f"{date.fromisoformat(f'{value}-01'):%Y-%m}"
    except ValueError:
        raise ValueError(f"'{value}' is not a month") from None
