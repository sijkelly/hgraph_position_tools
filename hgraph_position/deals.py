"""
Reads deals (pure).

A deal arrives in the form of a deal request: the JSON message that ``docs/etrm.md`` in ``hgraph_platform_tools``
describes.  The ETRM side sends it once the deal is processed there.  Its names are already the customer's own, so
nothing here depends on which ETRM they use or needs a product list.
"""

import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Mapping

from hgraph_position.fields import month, number, text

__all__ = ("Deal", "Delivery", "LeftOut", "read_deal", "read_deals")


@dataclass(frozen=True, kw_only=True)
class Delivery:
    """What a deal delivers in one month.

    :param month: As ``2027-01``.
    :param amount: Above zero if bought, below if sold.
    :param price: What was agreed, or ``None`` if that is an amount over or under an index, or an option's premium.
    """

    month: str
    amount: float
    price: float | None


@dataclass(frozen=True, kw_only=True)
class Deal:
    """One version of a deal.

    :param underlying: What it moves with: the price index, or the exchange's contract.  Peak and off-peak power are
        underlyings of their own, as their prices differ.
    :param unit: What amounts are in, and prices are per.
    :param type: ``Swap``, ``Future``, ``Physical`` or ``Option``.
    :param in_position: Whether what it delivers counts as a position.  An option's does not: only its risk does.
    :param book: This and those after it are empty if the message does not say.
    """

    reference: str
    version: int
    cancelled: bool
    underlying: str
    unit: str
    currency: str
    deliveries: tuple[Delivery, ...]
    type: str = ""
    in_position: bool = True
    book: str = ""
    trader: str = ""
    portfolio: str = ""
    counterparty: str = ""


@dataclass(frozen=True, kw_only=True)
class LeftOut:
    """A message that is not in the figures, and why.

    :param reference: The deal's, or which line it was on if the message does not say.
    :param version: 0 if the message does not say.
    """

    reference: str
    version: int
    reason: str


def _label(message: Mapping[str, Any], name: str) -> str:
    """Return something to group by.  A deal still counts without it."""
    value = message.get(name)
    return "" if value is None else str(value).strip()


def _type(message: Mapping[str, Any]) -> str:
    if message.get("optionType"):
        return "Option"
    if message.get("instrument"):
        return "Future"
    return "Physical" if message.get("deliveryPoint") else "Swap"


def _day(message: Mapping[str, Any], name: str) -> date:
    try:
        return date.fromisoformat(text(message, name))
    except ValueError:
        raise ValueError(f"Its {name} is not a date") from None


def _shares(message: Mapping[str, Any]) -> dict[str, float]:
    """Return how much of the total is delivered in each month, adding up to 1.

    A quantity per month is the same in each.  Any other is spread evenly over the days, which puts a clock change's
    hour of power in the wrong month but keeps the total.
    """
    start, end = _day(message, "startDate"), _day(message, "endDate")
    if end < start:
        raise ValueError("It ends before it starts")
    days: dict[str, int] = {}
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        first = max(start, date(year, month, 1))
        last = min(end, date(year, month, monthrange(year, month)[1]))
        days[f"{year:04d}-{month:02d}"] = (last - first).days + 1
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    if len(days) > 1 and message.get("settlementPeriods"):
        raise ValueError("Peak and off-peak hours over several months are not split yet")
    if message.get("quantityFrequency") == "PerMonth":
        return {each: 1 / len(days) for each in days}
    return {each: count / sum(days.values()) for each, count in days.items()}


def _underlying(message: Mapping[str, Any]) -> str:
    if message.get("instrument"):
        return text(message, "instrument")
    if not message.get("index") and message.get("deliveryPoint"):
        return text(message, "deliveryPoint")  # physical at a fixed price
    periods = message.get("settlementPeriods") or {}
    return " ".join(filter(None, (text(message, "index"), periods.get("loadType", ""))))


def _deliveries(message: Mapping[str, Any]) -> tuple[Delivery, ...]:
    side = text(message, "buySell")
    if side not in ("Buy", "Sell"):
        raise ValueError(f"It is neither a Buy nor a Sell but '{side}'")
    sign = 1 if side == "Buy" else -1
    unpriced = "differential" in message or bool(message.get("optionType"))
    if message.get("months"):
        return tuple(
            Delivery(
                month=month(text(entry, "month")),
                amount=sign * number(entry, "totalQuantity"),
                price=None if unpriced else number(entry, "price"),
            )
            for entry in message["months"]
        )
    is_future = "contractMonth" in message
    price = None if unpriced else number(message, "price" if is_future else "fixedPrice")
    shares = {month(text(message, "contractMonth")): 1.0} if is_future else _shares(message)
    total = sign * number(message, "totalQuantity")
    return tuple(Delivery(month=each, amount=total * share, price=price) for each, share in shares.items())


def read_deal(message: Mapping[str, Any], book_field: str = "") -> Deal:
    """:param book_field: The customer's name for the book in ``extraFields``, which is where a message has it.

    :raises ValueError: If the message cannot be counted, with the reason.
    """
    action = text(message, "action")
    if action not in ("new", "amend", "cancel"):
        raise ValueError(f"Its action '{action}' is not known")
    unit = text(message, "totalQuantityUnit")
    if unit != text(message, "priceUnit"):
        raise ValueError(f"Its quantity is in {unit} but its price is per {message['priceUnit']}")
    extra = message.get("extraFields")
    return Deal(
        reference=text(message, "reference"),
        version=int(number(message, "version")),
        cancelled=action == "cancel",
        underlying=_underlying(message),
        unit=unit,
        currency=text(message, "currency"),
        deliveries=() if action == "cancel" else _deliveries(message),
        type=_type(message),
        in_position=not message.get("optionType"),
        book=_label(extra if isinstance(extra, Mapping) else {}, book_field),
        trader=_label(message, "trader"),
        portfolio=_label(message, "portfolio"),
        counterparty=_label(message, "counterparty"),
    )


def read_deals(
    lines: Iterable[str], book_field: str = ""
) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], frozenset[str]]:
    """Read one message a line, and return each deal as it now stands, what is left out, and which are cancelled.

    The latest version of a deal counts, whatever order they come in, and a cancelled deal does not.  Where the latest
    cannot be read the deal is left out: an earlier version is known to be wrong.
    """
    latest: dict[str, Deal | LeftOut] = {}
    for at, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        reference, version = f"Line {at}", 0
        found: Deal | LeftOut
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError("It is not a deal")
            reference = text(message, "reference")
            version = int(number(message, "version"))
            found = read_deal(message, book_field)
        except json.JSONDecodeError:
            found = LeftOut(reference=reference, version=version, reason="It is not JSON")
        except (ValueError, AttributeError, TypeError) as exc:
            found = LeftOut(reference=reference, version=version, reason=str(exc))
        if reference not in latest or latest[reference].version <= version:
            latest[reference] = found
    deals = [found for found in latest.values() if isinstance(found, Deal)]
    return (
        tuple(deal for deal in deals if not deal.cancelled),
        tuple(found for found in latest.values() if isinstance(found, LeftOut)),
        frozenset(deal.reference for deal in deals if deal.cancelled),
    )
