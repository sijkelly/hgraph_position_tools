from datetime import date

import pytest

from hgraph_position.deals import Deal, Delivery, LeftOut
from hgraph_position.grid import grids, months_from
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


def test_twelve_months_start_with_this_one():
    months = months_from(DAY)
    assert (months[0], months[1], months[-1], len(months)) == ("2026-12", "2027-01", "2027-11", 12)


def test_positions_are_in_lots_with_later_months_added_up():
    deal = _deal(("2027-01", 20_000), ("2027-12", -10_000), ("2028-01", -25_000))
    (line,) = grids([deal], [], _price(), DAY)["position"]
    assert line["unit"] == "lots"
    assert line["months"] == [None, 2.0, *[None] * 10]
    assert (line["later"], line["total"]) == (-3.5, -1.5)


@pytest.mark.parametrize("prices", [{}, _price(lot=None), _price(unit="THERM")])
def test_without_a_lot_in_its_unit_a_position_stays_in_its_unit(prices):
    (line,) = grids([_deal(("2027-01", 20_000))], [], prices, DAY)["position"]
    assert (line["unit"], line["total"], line["later"]) == ("MMBTU", 20_000, None)


def test_a_total_with_a_month_that_cannot_be_valued_is_not_shown_as_whole():
    deal = _deal(("2027-01", 100), ("2027-02", 100))
    shown = grids([deal], [], _price(price=None, months={"2027-01": 4.0}), DAY)
    (line,) = shown["profit"]
    assert line["months"][1] == {"profit": 100.0, "price": 4.0, "why": ""}
    assert line["total"] == {"profit": None, "why": "No price"}
    assert shown["totals"] == [{"currency": "USD", "profit": 100.0, "missing": 1}]


def test_what_is_left_out_is_named():
    shown = grids([], [LeftOut(reference="D9", version=1, reason="Why")], {}, DAY)
    assert (shown["position"], shown["left_out"]) == ([], [{"reference": "D9", "reason": "Why"}])
