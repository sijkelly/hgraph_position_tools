import json
from typing import Any

import pytest

from hgraph_position.risk import Risks

RISK: dict[str, Any] = {
    "asOf": "2026-12-31T15:30:00Z",
    "reference": "D1",
    "version": 1,
    "currency": "USD",
    "unit": "MMBTU",
    "figures": [
        {"underlying": "GAS", "month": "2027-01", "delta": 1000, "gamma": 0, "vega": 5.5, "theta": -2, "profit": 7}
    ],
}


def _held(*changes):
    risks = Risks()
    risks.add(json.dumps({**RISK, **each}).encode() for each in changes)
    return risks


def test_a_risk_is_held_as_sent():
    risk = _held({}).latest()["D1"]
    assert (risk.version, risk.unit, risk.currency, risk.problem) == (1, "MMBTU", "USD", "")
    assert risk.figures[0].values == {"delta": 1000, "gamma": 0, "vega": 5.5, "theta": -2, "profit": 7}


LATER = {"asOf": "2026-12-31T16:00:00+00:00"}
EARLIER_ELSEWHERE = {"asOf": "2026-12-31T15:00:00-06:00"}  # 21:00 in UTC


@pytest.mark.parametrize("old,new", [({}, LATER), (LATER, {"version": 2}), (LATER, EARLIER_ELSEWHERE)])
@pytest.mark.parametrize("turned", [False, True])
def test_the_latest_version_and_then_the_latest_time_counts(old, new, turned):
    expected = _held(new).latest()
    assert _held(*((new, old) if turned else (old, new))).latest() == expected


@pytest.mark.parametrize(
    "changes", [{"reference": ""}, {"asOf": "today"}, {"asOf": "2026-12-31T15:30:00"}, {"version": None}]
)
def test_a_message_that_does_not_say_what_it_is_of_is_counted(changes):
    risks = _held({}, changes)
    risks.add(["{", "[]", ""])
    assert (list(risks.latest()), risks.unread) == (["D1"], 3)


@pytest.mark.parametrize(
    "changes,problem",
    [
        ({"unit": None}, "no unit"),
        ({"figures": None}, "no list of figures"),
        ({"figures": [{**RISK["figures"][0], "delta": "5"}]}, "delta is not a number"),
        ({"figures": [{**RISK["figures"][0], "month": "Jan"}]}, "'Jan' is not a month"),
    ],
)
def test_a_newer_risk_that_cannot_be_read_replaces_the_old_one(changes, problem):
    risk = _held({}, {**LATER, **changes}).latest()["D1"]
    assert problem in risk.problem and not risk.figures
