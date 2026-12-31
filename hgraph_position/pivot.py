"""
Adds positions up in whatever way a trader arranges them, like a pivot table (pure).

Only amounts of one underlying in one unit are added together.  Anything else shows as mixed, never as a sum.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Iterable, Mapping, Sequence

from hgraph_position.deals import Deal
from hgraph_position.months import months_from
from hgraph_position.prices import Price

__all__ = ("ACROSS", "GROUPS", "Layout", "pivot", "read_layout")

NOT_GIVEN = "Not given"
_LATER = "Later"

# What a trader can group by
GROUPS: Mapping[str, Callable[[Deal], str]] = {
    "Underlying": lambda deal: deal.underlying,
    "Book": lambda deal: deal.book,
    "Trader": lambda deal: deal.trader,
    "Portfolio": lambda deal: deal.portfolio,
    "Counterparty": lambda deal: deal.counterparty,
    "Type": lambda deal: deal.type,
    "Deal": lambda deal: deal.reference,
}
ACROSS = ("Month", "Quarter", "Book", "Trader", "Type")


@dataclass(frozen=True, kw_only=True)
class Layout:
    """
    :param rows: What goes down the side, outermost first: names in :data:`GROUPS`.
    :param across: What goes across: a name in :data:`ACROSS`.
    """

    rows: tuple[str, ...] = ("Underlying",)
    across: str = "Month"


@dataclass(frozen=True)
class _Part:
    """What one deal delivers in one month."""

    path: tuple[str, ...]
    column: str
    underlying: str
    unit: str
    amount: float


def read_layout(asked: Mapping[str, str]) -> Layout:
    """:param asked: ``rows``, separated by commas, and ``across``.

    :raises ValueError: If it cannot be shown.
    """
    rows = tuple(asked["rows"].split(",")) if "rows" in asked else Layout.rows
    across = asked.get("across", Layout.across)
    if unknown := [each for each in rows if each not in GROUPS]:
        raise ValueError(f"Rows cannot be grouped by '{unknown[0]}'")
    if len(set(rows)) != len(rows):
        raise ValueError("The rows are grouped by the same thing twice")
    if across not in ACROSS:
        raise ValueError(f"'{across}' cannot go across")
    return Layout(rows=rows, across=across)


def _quarter(month: str) -> str:
    return f"{month[:4]}-Q{(int(month[5:]) + 2) // 3}"


def _column(across: str, deal: Deal, month: str, last_month: str) -> str:
    if across not in ("Month", "Quarter"):
        return GROUPS[across](deal) or NOT_GIVEN
    if month > last_month:
        return _LATER
    return month if across == "Month" else _quarter(month)


def _columns(across: str, parts: Sequence[_Part], months: Sequence[str]) -> list[str]:
    if across not in ("Month", "Quarter"):
        return sorted({part.column for part in parts})
    every = list(months) if across == "Month" else sorted({_quarter(month) for month in months})
    return every + [_LATER] * any(part.column == _LATER for part in parts)


def _sum(parts: Sequence[_Part], prices: Mapping[str, Price]) -> dict[str, Any] | None:
    if not parts:
        return None
    kinds = {(part.underlying, part.unit) for part in parts}
    if len(kinds) > 1:
        return {
            "amount": None,
            "underlying": "",
            "unit": "",
            "why": "Different underlyings or units are not added together",
        }
    ((underlying, unit),) = kinds
    price = prices.get(underlying)
    lot = price.lot if price is not None and price.unit == unit else None
    amount = sum(part.amount for part in parts) / (lot or 1)
    return {"amount": amount, "underlying": underlying, "unit": "lots" if lot else unit, "why": ""}


def _lines(
    parts: Sequence[_Part], columns: Sequence[str], prices: Mapping[str, Price], depth: int
) -> Iterable[dict[str, Any]]:
    """Return a line for each name at this depth, each followed by the lines inside it."""
    inside: dict[str, list[_Part]] = {}
    for part in parts:
        inside.setdefault(part.path[depth], []).append(part)
    for name, found in sorted(inside.items()):
        by_column: dict[str, list[_Part]] = {}
        for part in found:
            by_column.setdefault(part.column, []).append(part)
        yield {
            "path": found[0].path[: depth + 1],
            "total": _sum(found, prices),
            "cells": [_sum(by_column.get(column, ()), prices) for column in columns],
        }
        if depth + 1 < len(found[0].path):
            yield from _lines(found, columns, prices, depth + 1)


def pivot(deals: Iterable[Deal], prices: Mapping[str, Price], layout: Layout, day: date) -> dict[str, Any]:
    """Return the grid as plain values, ready to be sent as JSON.  Months that are over are left out."""
    months = months_from(day)
    if layout.across == "Quarter":  # the last quarter is shown whole
        months = months_from(day, len(months) + -int(months[-1][5:]) % 3)
    parts = [
        _Part(
            tuple(GROUPS[row](deal) or NOT_GIVEN for row in layout.rows),
            _column(layout.across, deal, each.month, months[-1]),
            deal.underlying,
            deal.unit,
            each.amount,
        )
        for deal in deals
        for each in deal.deliveries
        if each.month >= months[0]
    ]
    columns = _columns(layout.across, parts, months)
    return {
        "rows": layout.rows,
        "across": layout.across,
        "groups": list(GROUPS),
        "acrosses": ACROSS,
        "columns": columns,
        "lines": list(_lines(parts, columns, prices, 0)),
    }
