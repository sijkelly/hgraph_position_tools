"""
Lays out everything the screen shows (pure).

The position goes as the trader arranges it.  Profit has underlyings down the side and months across.
"""

from datetime import date
from types import MappingProxyType
from typing import Any, Container, Mapping, Sequence

from hgraph_position.book import Cell, Row, book, totals
from hgraph_position.deals import Deal, LeftOut
from hgraph_position.months import months_from
from hgraph_position.pivot import Layout, pivot, why_no_risk
from hgraph_position.prices import Price
from hgraph_position.risk import Risk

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


def _not_counted(
    deals: Sequence[Deal], left_out: Sequence[LeftOut], known: Container[str], risks: Mapping[str, Risk], show: str
) -> list[dict[str, str]]:
    """Name everything that is missing from what is shown, with the reason.

    :param known: The references of all deals received, also those that are over, left out or cancelled.
    """
    named = [(each.reference, each.reason) for each in left_out]
    named += [(deal.reference, "Options are only in the risk figures") for deal in deals if not deal.in_position]
    if show != "Position":
        named += [
            (deal.reference, why) for deal in deals if (why := why_no_risk(deal, risks.get(deal.reference), show))
        ]
        named += [
            (reference, "The ETRM sent risk for this deal, but not the deal")
            for reference in risks
            if reference not in known
        ]
    return [{"reference": reference, "reason": reason} for reference, reason in named]


def grids(
    deals: Sequence[Deal],
    left_out: Sequence[LeftOut],
    prices: Mapping[str, Price],
    day: date,
    layout: Layout = Layout(),
    risks: Mapping[str, Risk] = MappingProxyType({}),
    cancelled: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Return both grids as plain values, ready to be sent as JSON.

    :param risks: By the deal's reference.
    :param cancelled: The references of deals that were cancelled, whose risk is not missed.
    """
    months = months_from(day)
    rows = book(deals, prices, months[0])
    open_deals = [deal for deal in deals if any(each.month >= months[0] for each in deal.deliveries)]
    used = [risks[deal.reference].as_of for deal in open_deals if deal.reference in risks]
    known = cancelled | {deal.reference for deal in deals} | {each.reference for each in left_out}
    return {
        "months": months,
        "position": pivot(deals, prices, layout, day, risks),
        "risk_as_of": min(used).isoformat() if used and layout.show != "Position" else "",
        "profit": [_profit_line(row, months) for row in rows],
        "totals": [
            {"currency": currency, "profit": profit, "missing": missing}
            for currency, (profit, missing) in totals(rows).items()
        ],
        "left_out": _not_counted(open_deals, left_out, known, risks, layout.show),
    }
