from datetime import date

import pytest

from hgraph_position.deals import Deal, Delivery, LeftOut
from hgraph_position.grid import grids
from hgraph_position.prices import Price

DAY = date(2026, 12, 31)


def _deal(*deliveries, unit="MMBTU"):
    return Deal(
        reference="D",
        version=1,
        cancelled=False,
        underlying="GAS",
        unit=unit,
        currency="USD",
        deliveries=tuple(Delivery(month=month, amount=amount, price=3.0) for month, amount in deliveries),
    )


def _price(**changes):
    return {"GAS": Price(**{"unit": "MMBTU", "currency": "USD", "price": 3.5, "lot": 10_000.0, **changes})}


def test_a_total_with_a_month_that_cannot_be_valued_is_not_shown_as_whole():
    deal = _deal(("2027-01", 100), ("2027-02", 100))
    shown = grids([deal], [], _price(price=None, months={"2027-01": 4.0}), DAY)
    (line,) = shown["profit"]
    assert line["months"][1] == {"profit": 100.0, "price": 4.0, "why": ""}
    assert line["total"] == {"profit": None, "why": "No price"}
    assert shown["totals"] == [{"currency": "USD", "profit": 100.0, "missing": 1}]


def test_what_is_left_out_is_named():
    shown = grids([], [LeftOut(reference="D9", version=1, reason="Why")], {}, DAY)
    assert (shown["position"]["lines"], shown["left_out"]) == ([], [{"reference": "D9", "reason": "Why"}])
