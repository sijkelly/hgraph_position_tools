from dataclasses import replace
from datetime import date, datetime, timezone

from hgraph_position.deals import Deal, Delivery, LeftOut
from hgraph_position.grid import grid
from hgraph_position.pivot import Layout
from hgraph_position.risk import Risk

DAY = date(2026, 12, 31)


def _deal(*deliveries, unit="MMBTU"):
    return Deal(
        reference="D",
        version=1,
        cancelled=False,
        underlying="GAS",
        unit=unit,
        deliveries=tuple(Delivery(month=month, amount=amount) for month, amount in deliveries),
    )


def test_what_is_left_out_is_named():
    shown = grid([], [LeftOut(reference="D9", version=1, reason="Why")], {}, DAY)
    assert (shown["position"]["lines"], shown["left_out"]) == ([], [{"reference": "D9", "reason": "Why"}])


def test_risk_that_is_missing_or_has_no_deal_is_named():
    risks = {
        name: Risk(reference=name, version=1, as_of=datetime(2026, 12, 31, hour, tzinfo=timezone.utc))
        for name, hour in [("D", 15), ("GONE", 9), ("NEVER SENT", 9)]
    }
    deals = [_deal(("2027-01", 1))]
    shown = grid(deals, [], {}, DAY, Layout(show="Delta"), risks, frozenset({"GONE"}))
    assert [each["reference"] for each in shown["left_out"]] == ["NEVER SENT"]
    assert shown["risk_as_of"] == "2026-12-31T15:00:00+00:00"
    assert [each["reference"] for each in grid(deals, [], {}, DAY, Layout(show="Delta"))["left_out"]] == ["D"]
    assert grid(deals, [], {}, DAY, risks=risks)["left_out"] == []


def test_an_option_is_named_only_where_it_is_missing():
    option = replace(_deal(("2027-01", 1)), in_position=False)
    risks = {"D": Risk(reference="D", version=1, as_of=datetime(2026, 12, 31, tzinfo=timezone.utc))}
    assert [each["reference"] for each in grid([option], [], {}, DAY, risks=risks)["left_out"]] == ["D"]
    assert grid([option], [], {}, DAY, Layout(show="Profit"), risks)["left_out"] == []
