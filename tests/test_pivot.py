from datetime import date, datetime, timezone

import pytest

from hgraph_position.deals import Deal, Delivery
from hgraph_position.lots import Lot
from hgraph_position.months import months_from
from hgraph_position.pivot import Layout, pivot, read_layout, why_no_risk
from hgraph_position.risk import Risk, RiskFigure

DAY = date(2026, 12, 31)
LOTS = {"GAS": Lot(unit="MMBTU", size=10_000.0)}


def _deal(*deliveries, reference="D", underlying="GAS", unit="MMBTU", **names):
    return Deal(
        reference=reference,
        version=1,
        cancelled=False,
        underlying=underlying,
        unit=unit,
        deliveries=tuple(Delivery(month=month, amount=amount) for month, amount in deliveries),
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


@pytest.mark.parametrize("lots", [{}, {"GAS": Lot(unit="TH", size=5.0)}])
def test_without_a_lot_in_its_unit_a_position_stays_in_its_unit(lots):
    (line,) = pivot([_deal(("2027-01", 20_000))], lots, Layout(), DAY)["lines"]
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


@pytest.mark.parametrize("layout", [Layout(), Layout(rows=("Trader", "Underlying"), across="Quarter", show="Vega")])
def test_a_layout_is_read_back(layout):
    assert read_layout({"rows": ",".join(layout.rows), "across": layout.across, "show": layout.show}) == layout
    assert read_layout({}) == Layout()


@pytest.mark.parametrize(
    "asked", [{"rows": "Weather"}, {"rows": ""}, {"rows": "Deal,Deal"}, {"across": "Deal"}, {"show": "Rho"}]
)
def test_a_layout_that_cannot_be_shown_is_refused(asked):
    with pytest.raises(ValueError):
        read_layout(asked)


def _risk(*figures, version=1, currency="USD"):
    return Risk(
        reference="",
        version=version,
        as_of=datetime(2026, 12, 31, tzinfo=timezone.utc),
        unit="MMBTU",
        currency=currency,
        figures=tuple(RiskFigure(underlying=name, month=month, values=values) for name, month, values in figures),
    )


def test_risk_is_added_up_as_the_etrm_sent_it():
    deals = [
        _deal(("2027-01", 1), reference="D1", underlying="GAS OPTION", in_position=False),
        _deal(("2027-01", 1), reference="D2"),
    ]
    risks = {
        "D1": _risk(("GAS", "2027-01", {"delta": 5_000.0}), ("GAS", "2026-11", {"delta": 90_000.0})),
        "D2": _risk(("GAS", "2027-01", {"delta": 20_000.0})),
    }
    (line,) = pivot(deals, LOTS, Layout(show="Delta"), DAY, risks)["lines"]
    assert (line["path"], line["total"]["amount"], line["total"]["unit"], line["waiting"]) == (("GAS",), 2.5, "lots", 0)


@pytest.mark.parametrize("currency,amount,label", [("USD", 7.0, ""), ("EUR", None, "Mixed")])
def test_money_is_added_up_over_underlyings_but_not_currencies(currency, amount, label):
    deals = [_deal(("2027-01", 1), reference=name, trader="A") for name in ("D1", "D2")]
    risks = {
        "D1": _risk(("GAS", "2027-01", {"vega": 3.0})),
        "D2": _risk(("OIL", "2027-01", {"vega": 4.0}), currency=currency),
    }
    (line,) = pivot(deals, LOTS, Layout(rows=("Trader",), show="Vega"), DAY, risks)["lines"]
    assert (line["total"]["amount"], line["total"]["label"]) == (amount, label)


def test_money_has_a_total_for_each_currency_that_says_what_is_missing():
    deals = [_deal(("2027-01", 1), reference=f"D{each}") for each in range(4)]
    risks = {
        "D0": _risk(("GAS", "2027-01", {"profit": 3.0}), ("GAS", "2027-02", {"profit": 1.0})),
        "D1": _risk(("OIL", "2027-01", {"profit": -5.0})),
        "D2": _risk(("OIL", "2027-01", {"profit": 8.0}), currency="EUR"),
    }
    totals = pivot(deals, LOTS, Layout(show="Profit"), DAY, risks)["totals"]
    assert [(line["total"]["unit"], line["total"]["amount"], line["waiting"]) for line in totals] == [
        ("EUR", 8.0, 1),
        ("USD", -1.0, 1),
    ]
    assert _amounts(totals[1])[1:3] == [-2.0, 1.0]
    assert pivot(deals, LOTS, Layout(), DAY)["totals"] == []


def test_a_deal_without_risk_is_waiting_and_not_nothing():
    deals = [_deal(("2027-01", 1), reference=name) for name in ("D1", "D2")]
    risks = {"D1": _risk(("GAS", "2027-01", {"delta": 10_000.0}))}
    both, first, second = pivot(deals, LOTS, Layout(rows=("Underlying", "Deal"), show="Delta"), DAY, risks)["lines"]
    assert (both["total"]["amount"], both["waiting"]) == (1.0, 1)
    assert (first["waiting"], second["waiting"], second["total"]["label"]) == (0, 1, "Waiting")
    over = _deal(("2026-11", 1))
    assert pivot([over], LOTS, Layout(show="Delta"), DAY)["lines"] == []


@pytest.mark.parametrize(
    "risk,why",
    [
        (None, "Waiting for the ETRM"),
        (_risk(version=2), "is for version 2, but the deal is at version 1"),
        (_risk(("GAS", "2027-01", {"vega": 1.0})), "sent no delta"),
        (_risk(("GAS", "2027-01", {"delta": 1.0})), ""),
    ],
)
def test_why_a_figure_is_missing_is_said(risk, why):
    assert why in why_no_risk(_deal(("2027-01", 1)), risk, "Delta")
    assert bool(why) == bool(why_no_risk(_deal(("2027-01", 1)), risk, "Delta"))


def test_an_option_is_not_a_position():
    assert pivot([_deal(("2027-01", 1), in_position=False)], LOTS, Layout(), DAY)["lines"] == []
