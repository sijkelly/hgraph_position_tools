from datetime import date

import pytest

from hgraph_position.deals import Deal, Delivery
from hgraph_position.months import months_from
from hgraph_position.pivot import Layout, pivot, read_layout
from hgraph_position.prices import Price

DAY = date(2026, 12, 31)
LOTS = {"GAS": Price(unit="MMBTU", currency="USD", price=3.5, lot=10_000.0)}


def _deal(*deliveries, reference="D", underlying="GAS", unit="MMBTU", **names):
    return Deal(
        reference=reference,
        version=1,
        cancelled=False,
        underlying=underlying,
        unit=unit,
        currency="USD",
        deliveries=tuple(Delivery(month=month, amount=amount, price=3.0) for month, amount in deliveries),
        **names,
    )


def _amounts(line):
    return [cell and cell["amount"] for cell in line["cells"]]


def test_twelve_months_start_with_this_one():
    months = months_from(DAY)
    assert (months[0], months[1], months[-1], len(months)) == ("2026-12", "2027-01", "2027-11", 12)


def test_positions_are_in_lots_with_later_months_added_up():
    deal = _deal(("2026-11", 90_000), ("2027-01", 20_000), ("2027-12", -10_000), ("2028-01", -25_000))
    shown = pivot([deal], LOTS, Layout(), DAY)
    (line,) = shown["lines"]
    assert shown["columns"] == [*months_from(DAY), "Later"]
    assert _amounts(line) == [None, 2.0, *[None] * 10, -3.5]
    assert (line["total"]["amount"], line["total"]["unit"]) == (-1.5, "lots")


@pytest.mark.parametrize(
    "prices",
    [{}, *({"GAS": Price(unit=u, currency="USD", price=1.0, lot=lot)} for u, lot in [("MMBTU", None), ("TH", 5.0)])],
)
def test_without_a_lot_in_its_unit_a_position_stays_in_its_unit(prices):
    (line,) = pivot([_deal(("2027-01", 20_000))], prices, Layout(), DAY)["lines"]
    assert (line["total"]["unit"], line["total"]["amount"]) == ("MMBTU", 20_000)


def test_rows_go_one_inside_another_and_a_missing_name_is_said():
    deals = [
        _deal(("2027-01", 10_000), reference="D1", trader="B"),
        _deal(("2027-01", 20_000), reference="D2", trader="A"),
        _deal(("2027-02", 5_000), reference="D3"),
    ]
    lines = pivot(deals, LOTS, Layout(rows=("Underlying", "Trader")), DAY)["lines"]
    assert [(line["path"], line["total"]["amount"]) for line in lines] == [
        (("GAS",), 3.5),
        (("GAS", "A"), 2.0),
        (("GAS", "B"), 1.0),
        (("GAS", "Not given"), 0.5),
    ]


@pytest.mark.parametrize("other", [{"underlying": "OIL"}, {"unit": "TH"}])
def test_different_things_are_never_added_up(other):
    deals = [_deal(("2027-01", 10_000), trader="A"), _deal(("2027-01", 1), ("2027-02", 7), trader="A", **other)]
    (line,) = pivot(deals, LOTS, Layout(rows=("Trader",)), DAY)["lines"]
    assert line["total"]["amount"] is None and line["total"]["why"]
    assert _amounts(line)[1:3] == [None, 7]
    assert (line["cells"][2]["underlying"], line["cells"][2]["unit"]) == (
        other.get("underlying", "GAS"),
        other.get("unit", "MMBTU"),
    )


def test_the_last_quarter_is_shown_whole():
    deal = _deal(("2027-11", 10_000), ("2027-12", 10_000), ("2028-01", 30_000))
    shown = pivot([deal], LOTS, Layout(across="Quarter"), DAY)
    assert shown["columns"] == ["2026-Q4", "2027-Q1", "2027-Q2", "2027-Q3", "2027-Q4", "Later"]
    assert _amounts(shown["lines"][0]) == [None, None, None, None, 2.0, 3.0]


def test_a_group_can_go_across():
    deals = [_deal(("2027-01", 10_000), type="Swap"), _deal(("2027-01", -20_000), type="Future")]
    shown = pivot(deals, LOTS, Layout(across="Type"), DAY)
    assert (shown["columns"], _amounts(shown["lines"][0])) == (["Future", "Swap"], [-2.0, 1.0])


@pytest.mark.parametrize("layout", [Layout(), Layout(rows=("Trader", "Underlying"), across="Quarter")])
def test_a_layout_is_read_back(layout):
    assert read_layout({"rows": ",".join(layout.rows), "across": layout.across}) == layout
    assert read_layout({}) == Layout()


@pytest.mark.parametrize("asked", [{"rows": "Weather"}, {"rows": ""}, {"rows": "Deal,Deal"}, {"across": "Deal"}])
def test_a_layout_that_cannot_be_shown_is_refused(asked):
    with pytest.raises(ValueError):
        read_layout(asked)
