import pytest

from hgraph_position.lots import Lot, read_lots


def test_lots_are_read():
    assert read_lots({"GAS": {"unit": "MMBTU", "size": 10000}}) == {"GAS": Lot(unit="MMBTU", size=10000.0)}


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"GAS": 10000},
        {"GAS": {"size": 10000}},
        {"GAS": {"unit": "MMBTU", "size": "10000"}},
        {"GAS": {"unit": "MMBTU", "size": 0}},
        {"GAS": {"unit": "MMBTU", "size": 10000, "price": 3.5}},
    ],
)
def test_wrong_lots_are_refused(data):
    with pytest.raises(ValueError):
        read_lots(data)
