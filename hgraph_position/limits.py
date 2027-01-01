"""
Compares the delta that the ETRM sent with the customer's limits on it, month by month (pure).

A limit is on one trader or on the whole book.  Nobody is shown a limit on more deals than they may see, since a part
of a book would look further from its limit than it is.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Mapping, Sequence

from hgraph_position.access import Access
from hgraph_position.deals import Deal, LeftOut
from hgraph_position.fields import month, number, text
from hgraph_position.lots import Lot
from hgraph_position.months import months_from
from hgraph_position.pivot import why_no_risk
from hgraph_position.risk import Risk

__all__ = ("CLOSE", "Limit", "check_limits", "read_limits")

CLOSE = 0.8  # Warn from this part of a limit, as the order management system does
_LOTS = "lots"
_ORDER = ("Reached", "Cannot compare", "Close", "Within")


@dataclass(frozen=True, kw_only=True)
class Limit:
    """How far delta may go either way in any one month.

    :param trader: Empty for the whole book.
    :param unit: What the amounts are in: never lots.
    :param months: The months that differ from ``each_month``.
    """

    underlying: str
    unit: str
    each_month: float
    trader: str = ""
    months: Mapping[str, float] = field(default_factory=dict)


def _read_limit(entry: Any, lots: Mapping[str, Lot]) -> Limit:
    if not isinstance(entry, dict):
        raise ValueError("It is not an object")
    if unknown := sorted(set(entry) - {"trader", "underlying", "unit", "each_month", "months"}):
        raise ValueError(f"It has an entry that means nothing here: {unknown[0]}")
    underlying, unit, size = text(entry, "underlying"), text(entry, "unit"), 1.0
    if unit == _LOTS:
        if underlying not in lots:
            raise ValueError("It is in lots, but the lots file does not say how large one is")
        unit, size = lots[underlying].unit, lots[underlying].size
    months = entry.get("months", {})
    if not isinstance(months, dict):
        raise ValueError("Its months are not an object")
    amounts = {month(name): number(months, name) * size for name in months}
    each_month = number(entry, "each_month") * size
    if min([each_month, *amounts.values()]) <= 0:
        raise ValueError("A limit must be above zero")
    return Limit(
        underlying=underlying,
        unit=unit,
        each_month=each_month,
        trader=text(entry, "trader") if "trader" in entry else "",
        months=amounts,
    )


def read_limits(data: Any, lots: Mapping[str, Lot]) -> tuple[Limit, ...]:
    """:raises ValueError: If any of it is wrong.  It says which by number, as whoever reads it may not see them all."""
    if not isinstance(data, list):
        raise ValueError("Limits must be a list")
    limits: dict[tuple[str, str], Limit] = {}
    for at, entry in enumerate(data, 1):
        try:
            limit = _read_limit(entry, lots)
            if (limit.trader, limit.underlying) in limits:
                raise ValueError("There is one for the same trader and underlying before it")
        except ValueError as exc:
            raise ValueError(f"Limit {at} is wrong. {exc}") from None
        limits[limit.trader, limit.underlying] = limit
    return tuple(limits.values())


def _line(limit: Limit, in_month: str, by_unit: Mapping[str, float], lot: Lot | None) -> dict[str, Any]:
    allowed = limit.months.get(in_month, limit.each_month)
    line: dict[str, Any] = {"who": limit.trader or "Whole book", "underlying": limit.underlying}
    line |= {"month": in_month, "why": ""}
    in_lots = lot is not None and lot.unit == limit.unit
    size = lot.size if lot is not None and in_lots else 1
    line |= {"limit": allowed / size, "unit": _LOTS if in_lots else limit.unit}
    if others := sorted(by_unit.keys() - {limit.unit}):
        why = f"The ETRM sent delta in {', '.join(others)}, but the limit is in {limit.unit}"
        return {**line, "delta": None, "percent": None, "status": "Cannot compare", "why": why}
    delta = by_unit[limit.unit]
    used = abs(delta) / allowed
    status = "Reached" if used >= 1 else "Close" if used >= CLOSE else "Within"
    # Rounded down, so that 100% always means reached
    return {**line, "delta": delta / size, "percent": int(used * 100), "status": status}


def check_limits(
    limits: Sequence[Limit],
    deals: Sequence[Deal],
    left_out: Sequence[LeftOut],
    risks: Mapping[str, Risk],
    cancelled: frozenset[str],
    lots: Mapping[str, Lot],
    day: date,
    access: Access,
    within: bool = False,
) -> dict[str, Any]:
    """Return the limits a person may see as plain values, the most urgent first.  Months that are over are left out.

    :param deals: All of them, whoever asks, and the same for ``left_out`` and ``risks``.
    :param within: Whether to return those that are not close too.  There can be thousands, so they are only counted.
    """
    everything = access.traders is None
    this_month = months_from(day)[0]
    # By trader, or empty for the whole book, then underlying, month and unit, so that no limit looks through every deal
    deltas: dict[tuple[str, str], dict[str, dict[str, float]]] = {}
    held: set[tuple[str, str]] = set()  # Which traders have a delta of which underlyings
    waiting: Counter[str] = Counter()
    times = []
    for deal in deals:
        if not (access.traders is None or deal.trader in access.traders):
            continue
        if all(each.month < this_month for each in deal.deliveries):
            continue
        risk = risks.get(deal.reference)
        if risk is None or why_no_risk(deal, risk, "Delta"):
            waiting[deal.trader] += 1
            continue
        times.append(risk.as_of)
        for each in risk.figures:
            if each.month >= this_month:
                held.add((deal.trader, each.underlying))
                for who in {"", deal.trader}:
                    by_unit = deltas.setdefault((who, each.underlying), {}).setdefault(each.month, {})
                    by_unit[risk.unit] = by_unit.get(risk.unit, 0.0) + each.values["delta"]

    seen = [limit for limit in limits if everything or limit.trader in (access.traders or ())]
    lines = []
    for limit in seen:
        by_month = deltas.get((limit.trader, limit.underlying), {})
        lines += [_line(limit, each, found, lots.get(limit.underlying)) for each, found in by_month.items()]
    lines.sort(key=lambda line: (_ORDER.index(line["status"]), -(line["percent"] or 0), line["month"], line["who"]))

    known = cancelled | {deal.reference for deal in deals} | {each.reference for each in left_out}
    # Nobody can say whose these are, so they may count towards any limit
    unplaced = len(left_out) + sum(reference not in known for reference in risks)
    limited = {(limit.trader, limit.underlying) for limit in limits}
    no_limit = {name for trader, name in held if not {("", name), (trader, name)} & limited}
    traders = {deal.trader for deal in deals}
    notes = [f"No limit is set for {', '.join(sorted(no_limit))}"] if no_limit else []
    notes += [
        f"A limit is set for the trader {name}, but no deal has that name"
        for name in sorted({limit.trader for limit in seen} - traders - {""})
    ]
    return {
        "lines": lines if within else [line for line in lines if line["status"] != "Within"],
        "within": sum(line["status"] == "Within" for line in lines),
        "missing": unplaced + sum(waiting.values()),
        "notes": notes,
        "as_of": min(times).isoformat() if times else "",
    }
