"""
The net position and the profit or loss of a set of deals, by underlying and delivery month (pure).

Months before the current one are over and left out.  Amounts in different units, and money in different currencies, are
never added together.
"""

from dataclasses import dataclass
from typing import Iterable, Mapping

from hgraph_position.deals import Deal
from hgraph_position.prices import Price

__all__ = ("Cell", "Row", "book", "totals")


@dataclass(frozen=True, kw_only=True)
class Cell:
    """One underlying in one month.

    :param amount: Above zero if long, below if short.
    :param profit: Below zero for a loss, or ``None`` if it cannot be worked out.
    :param why: Why there is no profit, or empty.
    """

    month: str
    amount: float
    price: float | None = None
    profit: float | None = None
    why: str = ""


@dataclass(frozen=True, kw_only=True)
class Row:
    underlying: str
    unit: str
    currency: str
    cells: tuple[Cell, ...]


def _price(price: Price | None, unit: str, currency: str, month: str) -> tuple[float | None, str]:
    if price is None:
        return None, "No price"
    if (price.unit, price.currency) != (unit, currency):
        return None, f"The price is in {price.currency} per {price.unit}, not {currency} per {unit}"
    now = price.for_month(month)
    return now, "" if now is not None else "No price"


def _cell(month: str, agreed: list[tuple[float, float | None]], now: float | None, why: str) -> Cell:
    amount = sum(each for each, _ in agreed)
    if now is None:
        return Cell(month=month, amount=amount, why=why)
    profit = 0.0
    for each, price in agreed:
        if price is None:
            return Cell(month=month, amount=amount, price=now, why="A deal here is priced against an index")
        profit += each * (now - price)
    return Cell(month=month, amount=amount, price=now, profit=profit)


def book(deals: Iterable[Deal], prices: Mapping[str, Price], this_month: str) -> tuple[Row, ...]:
    """:param this_month: As ``2027-01``."""
    agreed: dict[tuple[str, str, str], dict[str, list[tuple[float, float | None]]]] = {}
    for deal in deals:
        for each in deal.deliveries if deal.in_position else ():
            if each.month >= this_month:
                months = agreed.setdefault((deal.underlying, deal.unit, deal.currency), {})
                months.setdefault(each.month, []).append((each.amount, each.price))
    return tuple(
        Row(
            underlying=underlying,
            unit=unit,
            currency=currency,
            cells=tuple(
                _cell(month, each, *_price(prices.get(underlying), unit, currency, month))
                for month, each in sorted(months.items())
            ),
        )
        for (underlying, unit, currency), months in sorted(agreed.items())
    )


def totals(rows: Iterable[Row]) -> dict[str, tuple[float, int]]:
    """Return, for each currency, the profit so far and how many months are missing from it."""
    found: dict[str, tuple[float, int]] = {}
    for row in rows:
        for cell in row.cells:
            profit, missing = found.get(row.currency, (0.0, 0))
            found[row.currency] = (profit + (cell.profit or 0.0), missing + (cell.profit is None))
    return found
