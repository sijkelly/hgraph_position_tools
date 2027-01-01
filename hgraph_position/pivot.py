"""
Adds positions, risk and profit up in whatever way a trader arranges them, like a pivot table (pure).

Only amounts of one underlying in one unit, or money in one currency, are added together.  Anything else shows as
mixed, never as a sum.  Risk and profit are what the ETRM sent: a deal it has sent none for is
named, never taken as nothing.
"""

from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping, NamedTuple, Sequence

from hgraph_position.deals import Deal
from hgraph_position.lots import Lot
from hgraph_position.months import months_from
from hgraph_position.risk import Risk

__all__ = ("ACROSS", "FIGURES", "GROUPS", "Layout", "pivot", "read_layout", "why_no_risk")

NOT_GIVEN = "Not given"
_LATER = "Later"
_POSITION = "Position"

# What can be shown, and what it means.  All but the position are as the ETRM sends them
FIGURES: Mapping[str, str] = {
    _POSITION: "What is bought, less what is sold. Options are only in the other figures.",
    "Delta": "How much the book moves with the price, as an amount of the underlying.",
    "Gamma": "How much delta changes when the price goes up by 1.",
    "Vega": "What the book makes if volatility goes up by one point.",
    "Theta": "What the book makes as one day passes.",
    "Profit": "What the book has made since each deal was done.",
}
_MONEY = ("Vega", "Theta", "Profit")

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
    :param show: The figure: a name in :data:`FIGURES`.
    """

    rows: tuple[str, ...] = ("Underlying",)
    across: str = "Month"
    show: str = "Position"


class _Part(NamedTuple):
    """What one deal adds in one month.

    :param underlying: Empty for money.
    :param amount: ``None`` if the ETRM has not sent it.  Then there is no column either.
    """

    path: tuple[str, ...]
    column: str
    underlying: str
    unit: str
    amount: float | None


def read_layout(asked: Mapping[str, str]) -> Layout:
    """:param asked: ``rows``, separated by commas, ``across`` and ``show``.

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
    show = asked.get("show", Layout.show)
    if show not in FIGURES:
        raise ValueError(f"There is no figure called '{show}'")
    return Layout(rows=rows, across=across, show=show)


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
        return sorted({part.column for part in parts if part.amount is not None})
    every = list(months) if across == "Month" else sorted({_quarter(month) for month in months})
    return every + [_LATER] * any(part.column == _LATER and part.amount is not None for part in parts)


def _no_sum(label: str, why: str) -> dict[str, Any]:
    return {"amount": None, "underlying": "", "unit": "", "label": label, "why": why}


def _sum(parts: Sequence[_Part], lots: Mapping[str, Lot]) -> dict[str, Any] | None:
    if not parts:
        return None
    known = [part for part in parts if part.amount is not None]
    if not known:
        return _no_sum("Waiting", "The ETRM has not sent this figure. The reason is under the grid")
    kinds = {(part.underlying, part.unit) for part in known}
    if len(kinds) > 1:
        return _no_sum("Mixed", "Different underlyings or units are not added together")
    ((underlying, unit),) = kinds
    lot = lots.get(underlying)
    in_lots = lot is not None and lot.unit == unit
    amount = sum(part.amount or 0.0 for part in known) / (lot.size if lot is not None and in_lots else 1)
    return {"amount": amount, "underlying": underlying, "unit": "lots" if in_lots else unit, "label": "", "why": ""}


def _lines(
    parts: Sequence[_Part], columns: Sequence[str], lots: Mapping[str, Lot], depth: int
) -> Iterable[dict[str, Any]]:
    """Return a line for each name at this depth, each followed by the lines inside it."""
    inside: dict[str, list[_Part]] = {}
    for part in parts:
        inside.setdefault(part.path[depth], []).append(part)
    for name, found in sorted(inside.items()):
        by_column: dict[str, list[_Part]] = {}
        for part in found:
            if part.amount is not None:
                by_column.setdefault(part.column, []).append(part)
        yield {
            "path": found[0].path[: depth + 1],
            "total": _sum(found, lots),
            "waiting": sum(part.amount is None for part in found),
            "cells": [_sum(by_column.get(column, ()), lots) for column in columns],
        }
        if depth + 1 < len(found[0].path):
            yield from _lines(found, columns, lots, depth + 1)


def _totals(parts: Sequence[_Part], columns: Sequence[str]) -> list[dict[str, Any]]:
    """Return a line for all the money in each currency."""
    waiting = sum(part.amount is None for part in parts)
    found = []
    for currency in sorted({part.unit for part in parts if part.amount is not None}):
        known = [part for part in parts if part.amount is not None and part.unit == currency]
        cells = [_sum([part for part in known if part.column == column], {}) for column in columns]
        found.append({"path": [], "total": _sum(known, {}), "waiting": waiting, "cells": cells})
    return found


def why_no_risk(deal: Deal, risk: Risk | None, show: str) -> str:
    """Say why a figure of a deal is missing, or return nothing if it is there."""
    if risk is None:
        return "Waiting for the ETRM to send its figures"
    if risk.version != deal.version:
        return f"Its risk is for version {risk.version}, but the deal is at version {deal.version}"
    if risk.problem:
        return f"Its risk cannot be read. {risk.problem}"
    if any(show.lower() not in each.values for each in risk.figures):
        return f"The ETRM sent no {show.lower()} for it"
    return ""


def _amounts(deal: Deal, risk: Risk | None, show: str) -> Iterable[tuple[str, str, str, float | None]]:
    """Return the underlying, month, unit and amount of each part of a deal's figure."""
    if show == _POSITION:
        return [(deal.underlying, each.month, deal.unit, each.amount) for each in deal.deliveries if deal.in_position]
    if risk is None or why_no_risk(deal, risk, show):
        # Once for the whole deal, until its last month is over
        return [(deal.underlying, max(each.month for each in deal.deliveries), "", None)]
    unit = risk.currency if show in _MONEY else risk.unit
    return [(each.underlying, each.month, unit, each.values[show.lower()]) for each in risk.figures]


def pivot(
    deals: Iterable[Deal],
    lots: Mapping[str, Lot],
    layout: Layout,
    day: date,
    risks: Mapping[str, Risk] = MappingProxyType({}),
) -> dict[str, Any]:
    """Return the grid as plain values, ready to be sent as JSON.  Months that are over are left out.

    :param risks: By the deal's reference.
    """
    months = months_from(day)
    if layout.across == "Quarter":  # the last quarter is shown whole
        months = months_from(day, len(months) + -int(months[-1][5:]) % 3)
    parts = []
    for deal in deals:
        for underlying, month, unit, amount in _amounts(deal, risks.get(deal.reference), layout.show):
            if month < months[0]:
                continue
            names = (underlying if row == "Underlying" else GROUPS[row](deal) for row in layout.rows)
            path = tuple(name or NOT_GIVEN for name in names)
            column = _column(layout.across, deal, month, months[-1])
            parts.append(_Part(path, column, "" if layout.show in _MONEY else underlying, unit, amount))
    columns = _columns(layout.across, parts, months)
    return {
        "rows": layout.rows,
        "across": layout.across,
        "show": layout.show,
        "means": FIGURES[layout.show],
        "groups": list(GROUPS),
        "acrosses": ACROSS,
        "figures": list(FIGURES),
        "columns": columns,
        "totals": _totals(parts, columns) if layout.show in _MONEY else [],
        "lines": list(_lines(parts, columns, lots, 0)),
    }
