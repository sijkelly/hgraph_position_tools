import pytest

from hgraph_position.book import book, totals
from hgraph_position.deals import Deal, Delivery
from hgraph_position.prices import Price

GAS = {"GAS": Price(unit="MMBTU", currency="USD", price=3.5, months={"2027-01": 4.0})}


def _deal(amount, price, month="2027-01", underlying="GAS", unit="MMBTU", currency="USD"):
    return Deal(
        reference="D",
        version=1,
        cancelled=False,
        underlying=underlying,
        unit=unit,
        currency=currency,
        deliveries=(Delivery(month=month, amount=amount, price=price),),
    )


def _cell(deals, prices=GAS):
    ((cell,),) = [row.cells for row in book(deals, prices, "2027-01")]
    return cell


@pytest.mark.parametrize("amount,price,profit", [(1000, 3.0, 1000), (1000, 4.5, -500), (-1000, 3.0, -1000)])
def test_profit_is_what_the_price_moved_by(amount, price, profit):
    assert _cell([_deal(amount, price)]).profit == pytest.approx(profit)


def test_a_flat_position_keeps_the_profit_locked_in():
    cell = _cell([_deal(1000, 3.0), _deal(-1000, 3.2)])
    assert (cell.amount, cell.profit) == (0, pytest.approx(200))


def test_a_month_with_no_price_of_its_own_uses_the_underlyings():
    assert _cell([_deal(1000, 3.0, "2027-02")]).profit == pytest.approx(500)


@pytest.mark.parametrize(
    "prices,why",
    [
        ({}, "No price"),
        ({"GAS": Price(unit="MMBTU", currency="USD", months={"2027-02": 1.0})}, "No price"),
        ({"GAS": Price(unit="THERM", currency="GBP", price=1.0)}, "The price is in GBP per THERM, not USD per MMBTU"),
    ],
)
def test_no_usable_price_is_never_a_profit_of_nothing(prices, why):
    cell = _cell([_deal(1000, 3.0)], prices)
    assert (cell.amount, cell.profit, cell.why) == (1000, None, why)


def test_a_deal_against_an_index_counts_in_the_position_but_has_no_profit():
    cell = _cell([_deal(1000, 3.0), _deal(500, None)])
    assert (cell.amount, cell.profit) == (1500, None)
    assert "index" in cell.why


def test_months_that_are_over_are_left_out():
    assert book([_deal(1000, 3.0, "2026-12")], GAS, "2027-01") == ()


def test_units_and_currencies_are_never_added_together():
    rows = book([_deal(1, 3.0), _deal(1, 3.0, unit="THERM"), _deal(1, 3.0, currency="EUR")], GAS, "2027-01")
    assert len(rows) == 3
    assert totals(rows) == {"USD": (pytest.approx(1.0), 1), "EUR": (0.0, 1)}
