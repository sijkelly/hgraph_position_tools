"""
Lays out everything the screen shows (pure).

The position goes as the trader arranges it.  Profit has underlyings down the side and months across.
"""

from datetime import date
from typing import Any, Iterable, Mapping, Sequence

from hgraph_position.book import Cell, Row, book, totals
from hgraph_position.deals import Deal, LeftOut
from hgraph_position.months import months_from
from hgraph_position.pivot import Layout, pivot
from hgraph_position.prices import Price

__all__ = ("grids",)


def _profit(cells: Sequence[Cell]) -> dict[str, Any] | None:
    """Return the profit of several months, or why there is none: part of a sum is never shown as the whole."""
    if not cells:
        return None
    why = next((cell.why for cell in cells if cell.profit is None), "")
    return {"profit": None if why else sum(cell.profit or 0.0 for cell in cells), "why": why}


def _across(row: Row, months: Sequence[str]) -> tuple[list[Cell | None], list[Cell]]:
    by_month = {cell.month: cell for cell in row.cells}
    return [by_month.get(month) for month in months], [cell for cell in row.cells if cell.month > months[-1]]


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


def grids(
    deals: Sequence[Deal],
    left_out: Iterable[LeftOut],
    prices: Mapping[str, Price],
    day: date,
    layout: Layout = Layout(),
) -> dict[str, Any]:
    """Return both grids as plain values, ready to be sent as JSON."""
    months = months_from(day)
    rows = book(deals, prices, months[0])
    return {
        "months": months,
        "position": pivot(deals, prices, layout, day),
        "profit": [_profit_line(row, months) for row in rows],
        "totals": [
            {"currency": currency, "profit": profit, "missing": missing}
            for currency, (profit, missing) in totals(rows).items()
        ],
        "left_out": [{"reference": each.reference, "reason": each.reason} for each in left_out],
    }
