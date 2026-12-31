"""The screen in a real browser.  ``CHROMIUM_PATH`` uses one already installed instead of Playwright's own."""

import http.client
import os
import shutil
import threading
from datetime import date
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from hgraph_position.cli import figures
from hgraph_position.server import make_server

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.fixture
def book_files(tmp_path):
    for name in ("deals.jsonl", "prices.json"):
        shutil.copy(EXAMPLES / name, tmp_path / name)
    return tmp_path


@pytest.fixture
def port(book_files):
    def shown():
        warning = book_files / "warning"
        found = figures(book_files / "deals.jsonl", book_files / "prices.json", date(2026, 12, 31))
        return {**found, "warning": warning.read_text() if warning.exists() else ""}

    server = make_server(0, shown)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield server.server_port
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        yield browser
        browser.close()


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


def test_profit_has_its_price_and_says_what_is_missing(page):
    expect(_cells(page, "Profit and loss", "NG_NYMEX").nth(2)).to_have_text("+4,800at 3.6")
    expect(_cells(page, "Profit and loss", "WTI_NYMEX").nth(0)).to_have_text("No price")
    expect(page.get_by_role("row", name="All in USD")).to_contain_text("without 2 not valued")
    expect(page.get_by_role("region", name="Not in these figures")).to_contain_text("ORD-6-F1: Options")


def test_a_problem_hides_the_old_figures_until_it_is_put_right(page, book_files):
    expect(page.get_by_role("table").first).to_be_visible()
    prices = book_files / "prices.json"
    good = prices.read_text()
    prices.write_text('{"NG_NYMEX": {}}')
    expect(page.get_by_role("alert")).to_contain_text("needs a unit and a currency", timeout=8000)
    expect(page.get_by_role("table").first).to_be_hidden()
    prices.write_text(good)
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
