import json
from pathlib import Path
from typing import Any

import pytest

from hgraph_position.deals import read_deal, read_deals

EXAMPLES = Path(__file__).parents[1] / "examples" / "deals.jsonl"
SWAP: dict[str, Any] = {
    "action": "new",
    "reference": "D1",
    "version": 1,
    "buySell": "Buy",
    "startDate": "2027-01-01",
    "endDate": "2027-01-31",
    "index": "GAS",
    "fixedPrice": 3.0,
    "currency": "USD",
    "priceUnit": "MMBTU",
    "totalQuantity": 9000.0,
    "totalQuantityUnit": "MMBTU",
    "quantityFrequency": "Term",
}


def _amounts(**changes: Any) -> dict[str, float]:
    return {each.month: each.amount for each in read_deal({**SWAP, **changes}).deliveries}


def _lines(*messages: dict[str, Any]) -> list[str]:
    return [json.dumps({**SWAP, **message}) for message in messages]


def test_a_deal_says_what_it_can_be_grouped_by():
    names = {"trader": "T1", "portfolio": "P1", "counterparty": "C1", "extraFields": {"Desk Book": "B1"}}
    deal = read_deal({**SWAP, **names}, "Desk Book")
    assert (deal.trader, deal.portfolio, deal.counterparty, deal.book, deal.type) == ("T1", "P1", "C1", "B1", "Swap")


@pytest.mark.parametrize("extra", [{}, {"extraFields": None}, {"extraFields": ["B1"]}, {"trader": None}])
def test_a_deal_without_those_names_still_counts(extra):
    deal = read_deal({**SWAP, **extra}, "Desk Book")
    assert (deal.trader, deal.book, len(deal.deliveries)) == ("", "", 1)


def test_a_sale_is_below_zero():
    assert _amounts(buySell="Sell") == {"2027-01": -9000.0}


def test_a_total_over_a_quarter_is_spread_by_day():
    assert _amounts(endDate="2027-03-31") == pytest.approx({"2027-01": 3100, "2027-02": 2800, "2027-03": 3100})


def test_part_months_and_a_new_year():
    assert _amounts(startDate="2026-12-22", endDate="2027-01-20") == pytest.approx({"2026-12": 3000, "2027-01": 6000})


def test_a_quantity_per_month_is_the_same_in_each():
    found = _amounts(endDate="2027-03-31", quantityFrequency="PerMonth")
    assert found == pytest.approx({"2027-01": 3000, "2027-02": 3000, "2027-03": 3000})


def test_a_strip_uses_its_months_and_not_its_averages():
    months = [
        {"month": "2027-01", "quantity": 1.0, "totalQuantity": 1000.0, "price": 3.5},
        {"month": "2027-02", "quantity": 1.0, "totalQuantity": 8000.0, "price": 3.1},
    ]
    deal = read_deal({**SWAP, "endDate": "2027-02-28", "months": months})
    assert [(each.month, each.amount, each.price) for each in deal.deliveries] == [
        ("2027-01", 1000.0, 3.5),
        ("2027-02", 8000.0, 3.1),
    ]


def test_a_future_is_in_its_contract_month():
    future = {
        name: value for name, value in SWAP.items() if name not in ("index", "fixedPrice", "startDate", "endDate")
    }
    deal = read_deal({**future, "instrument": "GAS FUTURE", "contractMonth": "2027-02", "lots": 1, "price": 3.2})
    assert deal.underlying == "GAS FUTURE"
    assert [(each.month, each.price) for each in deal.deliveries] == [("2027-02", 3.2)]


def test_peak_power_is_an_underlying_of_its_own():
    assert read_deal({**SWAP, "settlementPeriods": {"loadType": "Peak"}}).underlying == "GAS Peak"


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"optionType": "Call"}, "Options are not counted yet"),
        ({"buySell": "Hold"}, "neither a Buy nor a Sell"),
        ({"action": "replace"}, "action 'replace' is not known"),
        ({"totalQuantity": None}, "totalQuantity is not a number"),
        ({"totalQuantity": float("nan")}, "totalQuantity is not a number"),
        ({"fixedPrice": "3"}, "fixedPrice is not a number"),
        ({"priceUnit": "THERM"}, "in MMBTU but its price is per THERM"),
        ({"endDate": "2026-12-31"}, "ends before it starts"),
        ({"currency": ""}, "no currency"),
        ({"endDate": "2027-02-28", "settlementPeriods": {"loadType": "Peak"}}, "several months are not split yet"),
    ],
)
def test_what_cannot_be_counted_says_why(changes, reason):
    with pytest.raises(ValueError, match=reason):
        read_deal({**SWAP, **changes})


@pytest.mark.parametrize("order", [(0, 1), (1, 0), (0, 1, 1, 0)])
def test_the_latest_version_counts_whatever_the_order_and_repeats_do_not(order):
    versions = _lines({}, {"version": 2, "action": "amend", "totalQuantity": 5000.0})
    deals, left_out = read_deals([versions[each] for each in order])
    assert [each.deliveries[0].amount for each in deals] == [5000.0]
    assert not left_out


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
@pytest.mark.parametrize("option", [{}, {"optionType": "Call"}])
def test_a_cancelled_deal_is_gone(order, option):
    versions = _lines(option, {**option, "version": 2, "action": "cancel"})
    assert read_deals([versions[each] for each in order]) == ((), ())


def test_a_deal_whose_latest_version_cannot_be_read_is_left_out():
    deals, left_out = read_deals(_lines({}, {"version": 2, "action": "amend", "fixedPrice": None}))
    assert not deals
    assert [(each.reference, each.version) for each in left_out] == [("D1", 2)]


def test_a_bad_line_does_not_stop_the_rest():
    deals, left_out = read_deals(["{", "[]", "", *_lines({})])
    assert [each.reference for each in deals] == ["D1"]
    assert [each.reference for each in left_out] == ["Line 1", "Line 2"]


def test_the_messages_the_order_management_system_sends_can_be_read():
    deals, left_out = read_deals(EXAMPLES.read_text().splitlines())
    assert len(deals) == 8  # one of the ten is cancelled, and one is an option
    assert [each.reference for each in left_out] == ["ORD-6-F1"]
