from datetime import date
from pathlib import Path

import pytest

from hgraph_position.access import EVERYTHING, Access, read_people
from hgraph_position.cli import figures, read_risks

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.fixture
def seen(tmp_path):
    """What each person sees of the example book, in which one deal is made somebody else's."""
    lines = (EXAMPLES / "deals.jsonl").read_text().splitlines()
    others = [line.replace("TRADER ONE", "TRADER TWO") if "ORD-6-F1" in line else line for line in lines]
    deals = tmp_path / "deals.jsonl"

    def look(access, *more, show="Delta"):
        deals.write_text("\n".join([*others, *more]))
        risks = read_risks(EXAMPLES / "risk.jsonl").latest()
        asked = {"show": show, "rows": "Deal"}
        return figures(deals, EXAMPLES / "lots.json", date(2026, 12, 31), asked, "", risks, access)

    return look


def _deals(found):
    return {line["path"][0] for line in found["position"]["lines"]}


def test_a_trader_sees_only_their_own_deals(seen):
    everything, one, two = (
        seen(access)
        for access in (
            EVERYTHING,
            Access(traders=frozenset({"TRADER ONE"})),
            Access(traders=frozenset({"TRADER TWO"})),
        )
    )
    assert _deals(two) == {"ORD-6-F1"}
    assert _deals(one) == _deals(everything) - {"ORD-6-F1"}
    assert (everything["sees"], two["sees"], two["warning"]) == ("", "TRADER TWO", "")


@pytest.mark.parametrize("show", ["Position", "Delta"])
def test_nothing_names_another_traders_deals(seen, show):
    assert "ORD-6-F1" in str(seen(EVERYTHING, show=show))
    assert "ORD-6-F1" not in str(seen(Access(traders=frozenset({"TRADER ONE"})), show=show))


def test_what_cannot_be_read_is_counted_but_not_named(seen):
    broken = '{"reference": "SECRET-1", "version": 1, "action": "new"}'
    assert "SECRET-1" in str(seen(EVERYTHING, broken))
    mine = seen(Access(traders=frozenset({"TRADER ONE"})), broken)
    assert "SECRET-1" not in str(mine)
    assert mine["warning"] == "Deals missing or not readable, which may be yours: 1"


def test_a_name_that_is_on_no_deal_is_pointed_out(seen):
    found = seen(Access(traders=frozenset({"Trader One"})))
    assert (_deals(found), found["warning"]) == (set(), "No deal has the trader Trader One")


def test_people_are_read():
    people = read_people({"a": {"traders": ["X", " Y "]}, "b": {"everything": True}})
    assert people == {"a": Access(traders=frozenset({"X", "Y"})), "b": EVERYTHING}


@pytest.mark.parametrize(
    "entry",
    [
        None,
        "X",
        {},
        {"traders": []},
        {"traders": "X"},
        {"traders": [""]},
        {"everything": False},
        {"everything": "no"},
        {"traders": ["X"], "everything": True},
    ],
)
def test_an_unclear_entry_gives_nobody_anything(entry):
    with pytest.raises(ValueError, match="a needs either"):
        read_people({"a": entry})
