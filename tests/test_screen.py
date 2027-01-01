"""The screen in a real browser."""

import http.client
import shutil
import threading
from datetime import date
from pathlib import Path

import pytest
from playwright.sync_api import expect

from hgraph_position.cli import figures, read_risks
from hgraph_position.server import make_server

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.fixture
def book_files(tmp_path):
    for name in ("deals.jsonl", "lots.json", "risk.jsonl", "limits.json"):
        shutil.copy(EXAMPLES / name, tmp_path / name)
    return tmp_path


@pytest.fixture
def port(book_files):
    def shown(asked, _user_id):
        warning = book_files / "warning"
        deals, lots, risk = (book_files / name for name in ("deals.jsonl", "lots.json", "risk.jsonl"))
        limits = book_files / "limits.json"
        risks = read_risks(risk).latest()
        found = figures(
            deals, lots, date(2026, 12, 31), asked, "OMS Book", risks, limits_file=limits if limits.exists() else None
        )
        return {**found, "warning": warning.read_text() if warning.exists() else ""}

    server = make_server(0, shown)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield server.server_port
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def page(browser, port):
    page = browser.new_page()
    page.goto(f"http://localhost:{port}")
    yield page
    page.close()


def _cells(page, table, underlying):
    row = page.get_by_role("table", name=table, exact=True).get_by_role("row").filter(has_text=underlying)
    return row.first.get_by_role("cell")


def test_positions_are_in_lots_and_signed(page):
    gas = _cells(page, "Position", "NG_NYMEX")
    expect(gas.nth(0)).to_have_text("+4.5")
    expect(gas.nth(2)).to_have_text("+2.5")  # January, the second month
    expect(_cells(page, "Position", "WTI_NYMEX").nth(0)).to_have_text("-1")
    expect(page.get_by_role("columnheader", name="Jan 27").first).to_be_visible()


def test_profit_is_added_up_with_a_total_that_says_what_is_missing(page):
    page.get_by_role("button", name="Profit", exact=True).click()
    gas = _cells(page, "Position", "NG_NYMEX")
    expect(gas.nth(2)).to_have_text("+4,800")  # January: 3,800 and 1,000
    total = page.get_by_role("row", name="All in USD")
    expect(total).to_contain_text("without 1 waiting for the ETRM")
    expect(total.get_by_role("cell").first).to_have_text("+81,550")


def test_limits_that_are_close_or_reached_stand_out_on_every_page(page):
    limits = page.get_by_role("region", name="Limits on delta")
    urgent = limits.get_by_role("table", name="Limits to look at").get_by_role("row")
    expect(urgent).to_have_count(3)
    expect(urgent.nth(1)).to_contain_text("TRADER ONEFeb 27+8.78 lots108%Reached")
    expect(urgent.nth(2)).to_contain_text("Whole bookFeb 27+8.710 lots87%Close")
    expect(limits).to_contain_text("A limit may be closer than it looks")
    expect(limits).to_contain_text("No limit is set for NG_HH_GD, PJM_WH_RT, PJM_WH_RT Peak.")
    within = limits.get_by_role("table", name="Within the limit")
    expect(within).to_be_hidden()
    limits.get_by_text("within the limit, as far as is known").click()
    expect(within).to_be_visible()
    expect(within.get_by_role("row")).to_have_count(5)  # with the names of the columns


def test_without_a_limits_file_nothing_is_said_of_limits(page, book_files):
    limits = page.get_by_role("region", name="Limits on delta")
    expect(limits).to_be_visible()
    (book_files / "limits.json").unlink()
    page.reload()
    expect(page.get_by_role("table", name="Position", exact=True)).to_be_visible()
    expect(limits).to_be_hidden()


def test_what_is_not_in_the_position_is_named(page):
    expect(page.get_by_role("region", name="Not in these figures")).to_contain_text("ORD-6-F1: An option")


def _names(page):
    """The names down the side of the position, without their units."""
    heads = page.get_by_role("table", name="Position", exact=True).get_by_role("rowheader")
    return heads.evaluate_all(
        "heads => heads.map(each => (each.querySelector('[aria-expanded]') ?? each.querySelector('.name').firstChild)"
        ".textContent.replace(/^[▸▾] /, ''))"
    )


def test_a_trader_arranges_a_page_and_it_is_kept(page):
    arrange = page.get_by_role("region", name="Arrange this page")
    arrange.get_by_role("button", name="+ Trader").click()
    arrange.get_by_role("button", name="Move Trader outwards").click()
    arrange.get_by_role("button", name="Quarter").click()
    page.get_by_label("Page name").fill("By trader")
    for _ in range(2):  # the second time after the page is loaded again
        expect(page.get_by_role("columnheader", name="Trader, Underlying")).to_be_visible()
        expect(page.get_by_role("columnheader", name="Q1 27")).to_be_visible()
        expect(page.get_by_role("button", name="By trader")).to_have_attribute("aria-pressed", "true")
        page.reload()


def test_each_page_has_its_own_layout(page):
    page.get_by_role("button", name="+ New page").click()
    page.get_by_role("button", name="Type", exact=True).click()
    expect(page.get_by_role("columnheader", name="Swap")).to_be_visible()
    page.get_by_role("button", name="Page 1").click()
    expect(page.get_by_role("columnheader", name="Swap")).to_be_hidden()
    page.get_by_role("button", name="Page 2").click()
    page.get_by_role("button", name="Remove page").click()
    expect(page.get_by_role("button", name="Page 2")).to_have_count(0)


def test_rows_move_and_fold_and_stay_so(page):
    page.get_by_role("button", name="+ Deal").click()
    expect(page.get_by_role("button", name="▾ NG_NYMEX", exact=True)).to_be_visible()
    before = [name for name in _names(page) if not name.startswith("ORD")]
    page.get_by_role("button", name=f"Move {before[1]} up", exact=True).click()
    page.get_by_role("button", name=f"▾ {before[1]}", exact=True).click()
    for _ in range(2):
        expect(page.get_by_role("button", name=f"▸ {before[1]}", exact=True)).to_be_visible()
        assert _names(page)[:2] == [before[1], before[0]]
        page.reload()


def test_rows_and_groups_can_be_dragged(page):
    table = page.get_by_role("table", name="Position", exact=True)
    expect(table.get_by_role("rowheader").first).to_be_visible()
    before = _names(page)
    assert len(set(before)) == len(before) > 1
    table.get_by_role("rowheader").last.drag_to(table.get_by_role("rowheader").first)
    assert _names(page) == [before[-1], *before[:-1]]
    page.get_by_role("button", name="+ Trader").click()
    page.locator(".chip", has_text="Trader").drag_to(page.locator(".chip", has_text="Underlying"))
    expect(page.get_by_role("columnheader", name="Trader, Underlying")).to_be_visible()


def test_different_underlyings_are_not_added_up(page):
    page.get_by_role("button", name="+ Trader").click()
    page.get_by_role("button", name="Take Underlying away").click()
    expect(page.get_by_role("table", name="Position", exact=True).get_by_text("Mixed").first).to_be_visible()


def test_the_risk_the_etrm_sent_is_added_up(page):
    page.get_by_role("button", name="Delta", exact=True).click()
    gas = _cells(page, "Position", "NG_NYMEX")
    expect(gas.nth(3)).to_have_text("+8.7")  # February: 1.5 of swaps, 5 of futures and 2.2 of the option
    expect(_cells(page, "Position", "WTI_NYMEX").nth(0)).to_have_text("Waiting")
    expect(page.get_by_role("region", name="Not in these figures")).to_contain_text("ORD-10-F1: Waiting for the ETRM")
    expect(page.get_by_text("The oldest figure is from")).to_be_visible()
    page.get_by_role("button", name="Vega", exact=True).click()
    expect(gas.nth(0)).to_have_text("+2,900")
    page.get_by_role("button", name="+ New page").click()
    page.get_by_role("button", name="+ Book").click()
    page.get_by_role("button", name="Take Underlying away").click()
    expect(page.get_by_text("without 1 waiting for the ETRM").first).to_be_visible()


def test_a_page_that_cannot_be_shown_can_be_left(page):
    page.get_by_role("button", name="+ New page").click()
    page.evaluate("""() => {
        const kept = JSON.parse(localStorage.getItem("pages"));
        kept.pages[1].rows = ["Weather"];
        localStorage.setItem("pages", JSON.stringify(kept));
    }""")
    page.reload()
    expect(page.get_by_role("alert")).to_contain_text("'Weather'")
    page.get_by_role("button", name="Remove page").click()
    expect(page.get_by_role("table").first).to_be_visible()


def test_a_problem_hides_the_old_figures_until_it_is_put_right(page, book_files):
    expect(page.get_by_role("table").first).to_be_visible()
    lots = book_files / "lots.json"
    good = lots.read_text()
    lots.write_text('{"NG_NYMEX": {}}')
    expect(page.get_by_role("alert")).to_contain_text("needs a unit and a size", timeout=8000)
    expect(page.get_by_role("table").first).to_be_hidden()
    lots.write_text(good)
    expect(page.get_by_role("table").first).to_be_visible(timeout=8000)


def test_a_warning_shows_beside_the_figures(page, book_files):
    expect(page.get_by_role("table").first).to_be_visible()
    expect(page.get_by_role("status")).to_be_hidden()
    (book_files / "warning").write_text("New deals are not arriving")
    expect(page.get_by_role("status")).to_have_text("New deals are not arriving", timeout=8000)
    expect(page.get_by_role("table").first).to_be_visible()


def test_a_name_from_a_deal_is_never_run_as_code(page, book_files):
    deals = book_files / "deals.jsonl"
    deals.write_text(deals.read_text().replace("WTI_NYMEX", "<img src=x>"))
    expect(page.get_by_role("rowheader", name="<img src=x>").first).to_be_visible(timeout=8000)
    assert page.locator("img").count() == 0


@pytest.mark.parametrize("host,status", [("localhost", 200), ("127.0.0.1", 200), ("other-site.example", 403)])
def test_only_this_computer_is_answered(port, host, status):
    connection = http.client.HTTPConnection("127.0.0.1", port)
    connection.request("GET", "/figures", headers={"Host": f"{host}:{port}"})
    assert connection.getresponse().status == status
    connection.close()


def test_no_other_file_is_served(port):
    connection = http.client.HTTPConnection("127.0.0.1", port)
    connection.request("GET", "/../server.py")
    assert connection.getresponse().status == 404
    connection.close()
