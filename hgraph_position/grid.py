"""
Lays the figures out as a trader reads them: underlyings down the side and months across (pure).

Positions are in lots, or in the underlying's own unit if it is not traded in lots.
"""

from datetime import date
from typing import Any, Iterable, Mapping, Sequence

from hgraph_position.book import Cell, Row, book, totals
from hgraph_position.deals import Deal, LeftOut
from hgraph_position.prices import Price

__all__ = ("grids", "months_from")

_MONTHS = 12


def months_from(day: date, count: int = _MONTHS) -> list[str]:
    """Return the month of a day and those after it, as ``2027-01``."""
    first = day.year * 12 + day.month - 1
    return [f"{each // 12:04d}-{each % 12 + 1:02d}" for each in range(first, first + count)]


def _profit(cells: Sequence[Cell]) -> dict[str, Any] | None:
    """Return the profit of several months, or why there is none: part of a sum is never shown as the whole."""
    if not cells:
        return None
    why = next((cell.why for cell in cells if cell.profit is None), "")
    return {"profit": None if why else sum(cell.profit or 0.0 for cell in cells), "why": why}


def _across(row: Row, months: Sequence[str]) -> tuple[list[Cell | None], list[Cell]]:
    by_month = {cell.month: cell for cell in row.cells}
    return [by_month.get(month) for month in months], [cell for cell in row.cells if cell.month > months[-1]]


def _position_line(row: Row, months: Sequence[str], prices: Mapping[str, Price]) -> dict[str, Any]:
    price = prices.get(row.underlying)
    lot = price.lot if price is not None and price.unit == row.unit else None
    cells, later = _across(row, months)
    return {
        "underlying": row.underlying,
        "unit": "lots" if lot else row.unit,
        "months": [cell and cell.amount / (lot or 1) for cell in cells],
        "later": sum(cell.amount for cell in later) / (lot or 1) if later else None,
        "total": sum(cell.amount for cell in row.cells) / (lot or 1),
    }


def _profit_line(row: Row, months: Sequence[str]) -> dict[str, Any]:
    cells, later = _across(row, months)
    return {
        "underlying": row.underlying,
        "currency": row.currency,
        "unit": row.unit,
        "months": [cell and {"profit": cell.profit, "price": cell.price, "why": cell.why} for cell in cells],
        "later": _profit(later),
        "total": _profit(row.cells),
    }


def grids(deals: Iterable[Deal], left_out: Iterable[LeftOut], prices: Mapping[str, Price], day: date) -> dict[str, Any]:
    """Return both grids as plain values, ready to be sent as JSON."""
    months = months_from(day)
    rows = book(deals, prices, months[0])
    return {
        "months": months,
        "position": [_position_line(row, months, prices) for row in rows],
        "profit": [_profit_line(row, months) for row in rows],
        "totals": [
            {"currency": currency, "profit": profit, "missing": missing}
            for currency, (profit, missing) in totals(rows).items()
        ],
        "left_out": [{"reference": each.reference, "reason": each.reason} for each in left_out],
    }
