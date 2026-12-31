"""Reads how large one lot of each underlying is (pure)."""

from dataclasses import dataclass
from typing import Any

from hgraph_position.fields import number, text

__all__ = ("Lot", "read_lots")


@dataclass(frozen=True, kw_only=True)
class Lot:
    """:param size: How much of the unit is one lot."""

    unit: str
    size: float


def read_lots(data: Any) -> dict[str, Lot]:
    """:raises ValueError: If any of it is wrong: a size is never guessed or skipped."""
    if not isinstance(data, dict):
        raise ValueError("Lots must be an object with an entry for each underlying")
    lots = {}
    for underlying, entry in data.items():
        if not isinstance(entry, dict) or set(entry) != {"unit", "size"}:
            raise ValueError(f"The lot of {underlying} needs a unit and a size, and nothing else")
        try:
            lots[underlying] = Lot(unit=text(entry, "unit"), size=number(entry, "size"))
        except ValueError as exc:
            raise ValueError(f"The lot of {underlying} is wrong. {exc}") from None
        if lots[underlying].size <= 0:
            raise ValueError(f"The lot of {underlying} must be above zero")
    return lots
