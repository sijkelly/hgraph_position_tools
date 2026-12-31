from datetime import date, datetime, timezone

import pytest

from hgraph_position.deals import Deal, Delivery, LeftOut
from hgraph_position.grid import grids
from hgraph_position.pivot import Layout
from hgraph_position.prices import Price
from hgraph_position.risk import Risk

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


def test_risk_that_is_missing_or_has_no_deal_is_named():
    risks = {
        name: Risk(reference=name, version=1, as_of=datetime(2026, 12, 31, hour, tzinfo=timezone.utc))
        for name, hour in [("D", 15), ("GONE", 9), ("NEVER SENT", 9)]
    }
    deals = [_deal(("2027-01", 1))]
    shown = grids(deals, [], {}, DAY, Layout(show="Delta"), risks, frozenset({"GONE"}))
    assert [each["reference"] for each in shown["left_out"]] == ["NEVER SENT"]
    assert shown["risk_as_of"] == "2026-12-31T15:00:00+00:00"
    assert [each["reference"] for each in grids(deals, [], {}, DAY, Layout(show="Delta"))["left_out"]] == ["D"]
    assert grids(deals, [], {}, DAY, risks=risks)["left_out"] == []
