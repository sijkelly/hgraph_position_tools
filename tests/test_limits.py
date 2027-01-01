from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from hgraph_position.access import EVERYTHING, Access
from hgraph_position.deals import Deal, Delivery, LeftOut
from hgraph_position.limits import Limit, check_limits, read_limits
from hgraph_position.lots import Lot
from hgraph_position.risk import Risk, RiskFigure

DAY = date(2026, 12, 31)
LOTS = {"GAS": Lot(unit="MMBTU", size=10_000.0)}
WHOLE = Limit(underlying="GAS", unit="MMBTU", each_month=100_000)
ANN = replace(WHOLE, trader="Ann")
ONLY_ANN = Access(traders=frozenset({"Ann"}))


def _book(*entries):
    """:param entries: The trader, underlying, month, unit and delta of each deal.  A delta of ``None`` was not sent."""
    deals, risks = [], {}
    for at, (trader, underlying, month, unit, delta) in enumerate(entries):
        name = f"D{at}"
        deliveries = (Delivery(month=month, amount=1),)
        deals.append(
            Deal(
                reference=name,
                version=1,
                cancelled=False,
                underlying=underlying,
                unit=unit,
                deliveries=deliveries,
                trader=trader,
            )
        )
        if delta is not None:
            figure = RiskFigure(underlying=underlying, month=month, values={"delta": delta})
            as_of = datetime(2026, 12, 31, 9 + at, tzinfo=timezone.utc)
            risks[name] = Risk(reference=name, version=1, as_of=as_of, unit=unit, figures=(figure,))
    return deals, risks


def _check(limits, *entries, access=EVERYTHING, left_out=(), lots=LOTS):
    deals, risks = _book(*entries)
    return check_limits(limits, deals, left_out, risks, frozenset(), lots, DAY, access, within=True)


@pytest.mark.parametrize(
    "delta,percent,status",
    [
        (79_999, 79, "Within"),
        (80_000, 80, "Close"),
        (-80_000, 80, "Close"),
        (99_999, 99, "Close"),
        (100_000, 100, "Reached"),
        (-150_000, 150, "Reached"),
    ],
)
def test_a_limit_counts_both_ways_and_warns_before_it_is_reached(delta, percent, status):
    (line,) = _check([WHOLE], ("Ann", "GAS", "2027-01", "MMBTU", delta))["lines"]
    assert (line["percent"], line["status"]) == (percent, status)
    assert (line["delta"], line["limit"], line["unit"]) == (delta / 10_000, 10, "lots")


def test_deals_are_netted_within_a_month_but_not_across_months():
    limit = replace(WHOLE, months={"2027-02": 50_000})
    entries = [("Ann", 90_000, "2027-01"), ("Bob", -60_000, "2027-01"), ("Bob", -60_000, "2027-02")]
    shown = _check([limit], *((who, "GAS", month, "MMBTU", delta) for who, delta, month in entries))
    found = [(line["month"], line["delta"], line["percent"]) for line in shown["lines"]]
    assert found == [("2027-02", -6, 120), ("2027-01", 3, 30)]
    assert shown["as_of"] == "2026-12-31T09:00:00+00:00"


def test_months_that_are_over_do_not_count():
    shown = _check([WHOLE], ("Ann", "GAS", "2026-11", "MMBTU", 500_000), ("Ann", "GAS", "2026-11", "MMBTU", None))
    assert (shown["lines"], shown["missing"]) == ([], 0)


def test_a_trader_is_shown_their_own_limits_and_never_part_of_another():
    entries = [("Ann", "GAS", "2027-01", "MMBTU", 90_000), ("Bob", "GAS", "2027-01", "MMBTU", 90_000)]
    limits = [WHOLE, ANN, replace(WHOLE, trader="Bob")]
    seen = _check(limits, *entries, ("Bob", "GAS", "2027-01", "MMBTU", None), access=ONLY_ANN)
    assert [(line["who"], line["percent"]) for line in seen["lines"]] == [("Ann", 90)]
    assert (seen["missing"], seen["notes"]) == (0, [])
    every = _check(limits, *entries)["lines"]
    assert [(line["who"], line["percent"]) for line in every] == [("Whole book", 180), ("Ann", 90), ("Bob", 90)]


def test_deals_that_cannot_be_counted_are_said():
    left_out = [LeftOut(reference="D9", version=1, reason="Why")]
    entries = [("Ann", "GAS", "2027-01", "MMBTU", 1), ("Ann", "GAS", "2027-01", "MMBTU", None)]
    assert _check([WHOLE], *entries, left_out=left_out)["missing"] == 2
    # Nobody knows whose the unreadable one is
    assert _check([ANN], *entries, left_out=left_out, access=ONLY_ANN)["missing"] == 2
    _, risks = _book(*entries)
    assert check_limits([WHOLE], [], [], risks, frozenset(), LOTS, DAY, EVERYTHING)["missing"] == 1
    assert check_limits([WHOLE], [], [], risks, frozenset({"D0"}), LOTS, DAY, EVERYTHING)["missing"] == 0


def test_another_unit_is_never_compared():
    shown = _check([WHOLE], ("Ann", "GAS", "2027-01", "TH", 5), ("Ann", "GAS", "2027-01", "MMBTU", 5))
    (line,) = shown["lines"]
    assert (line["status"], line["delta"], line["percent"]) == ("Cannot compare", None, None)
    assert line["why"] == "The ETRM sent delta in TH, but the limit is in MMBTU"


def test_what_has_no_limit_and_a_name_that_matches_nothing_are_said():
    entries = [("Ann", "GAS", "2027-01", "MMBTU", 1), ("Ann", "OIL", "2027-01", "BBL", 1)]
    assert _check([ANN, replace(WHOLE, trader="Anne")], *entries)["notes"] == [
        "No limit is set for OIL",
        "A limit is set for the trader Anne, but no deal has that name",
    ]


def test_limits_can_be_in_lots():
    data = [{"trader": "Ann", "underlying": "GAS", "unit": "lots", "each_month": 10, "months": {"2027-02": 4}}]
    assert read_limits(data, LOTS) == (replace(ANN, months={"2027-02": 40_000}),)


GOOD = {"underlying": "GAS", "unit": "MMBTU", "each_month": 5}


@pytest.mark.parametrize(
    "data,problem",
    [
        ({}, "must be a list"),
        ([GOOD, 5], "Limit 2 is wrong. It is not an object"),
        ([{**GOOD, "book": "B"}], "means nothing here: book"),
        ([{**GOOD, "trader": ""}], "no trader"),
        ([{**GOOD, "each_month": 0}], "above zero"),
        ([{**GOOD, "each_month": "5"}], "each_month is not a number"),
        ([{**GOOD, "months": {"2027-01": -1}}], "above zero"),
        ([{**GOOD, "months": {"Jan": 1}}], "'Jan' is not a month"),
        ([{**GOOD, "months": []}], "months are not an object"),
        ([{**GOOD, "underlying": "OIL", "unit": "lots"}], "how large one is"),
        ([GOOD, GOOD], "Limit 2 is wrong. There is one for the same"),
    ],
)
def test_a_wrong_limit_is_refused(data, problem):
    with pytest.raises(ValueError, match=problem):
        read_limits(data, LOTS)


def test_limits_that_are_not_close_are_only_counted_unless_asked_for():
    deals, risks = _book(("Ann", "GAS", "2027-01", "MMBTU", 1), ("Ann", "GAS", "2027-02", "MMBTU", 90_000))
    shown = check_limits([WHOLE], deals, [], risks, frozenset(), LOTS, DAY, EVERYTHING)
    assert ([line["month"] for line in shown["lines"]], shown["within"]) == (["2027-02"], 1)
