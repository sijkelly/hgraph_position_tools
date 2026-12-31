"""Signing in, in a real browser, with a stand-in for the company's identity provider."""

import argparse
import http.client
import json
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from playwright.sync_api import expect

from hgraph_position import cli
from hgraph_position.cli import main
from hgraph_position.server import make_server
from hgraph_position.sign_in import SignIn

EXAMPLES = Path(__file__).parents[1] / "examples"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _serve(server):
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    return thread


@pytest.fixture
def company():
    """An identity provider that lets ``user`` in without asking, or nobody if it is empty."""

    class Company(BaseHTTPRequestHandler):
        user = "terry"
        nonce = ""
        issuer = ""

        def do_GET(self):
            url = urlsplit(self.path)
            asked = dict(parse_qsl(url.query))
            here = Company.issuer
            if url.path == "/authorize":
                Company.nonce = asked["nonce"]
                answer = {"code": "c"} if Company.user else {"error": "access_denied"}
                self._go(f"{asked['redirect_uri']}?{urlencode({**answer, 'state': asked['state']})}")
            elif url.path == "/sign-out":
                self._go(asked["post_logout_redirect_uri"])
            elif url.path == "/keys":
                jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(_KEY.public_key()))
                self._send({"keys": [{**jwk, "kid": "k", "use": "sig", "alg": "RS256"}]})
            else:
                pages = {"authorization": "authorize", "token": "token", "end_session": "sign-out"}
                found = {f"{name}_endpoint": f"{here}/{path}" for name, path in pages.items()}
                self._send({"issuer": here, "jwks_uri": f"{here}/keys", **found})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            claims = {
                "iss": Company.issuer,
                "aud": "position-tool",
                "sub": Company.user,
                "name": f"<b>{Company.user}</b>",
                "nonce": Company.nonce,
                "exp": int(time.time()) + 300,
            }
            token = jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": "k"})
            self._send({"id_token": token, "refresh_token": "r"})

        def _go(self, address):
            self.send_response(302)
            self.send_header("Location", address)
            self.end_headers()

        def _send(self, document):
            body = json.dumps(document).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Company)
    Company.issuer = f"http://127.0.0.1:{server.server_port}"
    thread = _serve(server)
    yield Company
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def tool(company, tmp_path, monkeypatch):
    """The whole tool as ``--public-url`` starts it, with its address and its people file."""
    for name in ("deals.jsonl", "lots.json"):
        shutil.copy(EXAMPLES / name, tmp_path / name)
    people = tmp_path / "people.json"
    people.write_text(json.dumps({"terry": {"traders": ["TRADER ONE"]}, "sam": {"everything": True}}))
    monkeypatch.setenv("OIDC_ISSUER", company.issuer)
    monkeypatch.setenv("OIDC_CLIENT_ID", "position-tool")
    # The address has to be known before the port is, so take a free one first
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as free:
        port = free.server_port
    started, servers = threading.Event(), []

    def make(*arguments):
        servers.append(make_server(*arguments))
        started.set()
        return servers[0]

    monkeypatch.setattr(cli, "make_server", make)
    options = ["--deals", str(tmp_path / "deals.jsonl"), "--lots", str(tmp_path / "lots.json")]
    options += ["--as-of", "2026-12-31", "--serve", str(port), "--people", str(people)]
    thread = threading.Thread(target=main, args=([*options, "--public-url", f"http://localhost:{port}"],))
    thread.start()
    assert started.wait(5)
    yield argparse.Namespace(url=f"http://localhost:{port}", port=port, people=people, pages=tmp_path / "pages")
    servers[0].shutdown()
    thread.join()


@pytest.fixture
def page(browser):
    page = browser.new_context().new_page()
    yield page
    page.context.close()


def _ask(tool, method="GET", path="/figures", **headers):
    connection = http.client.HTTPConnection("127.0.0.1", tool.port)
    connection.request(method, path, headers={"Host": f"localhost:{tool.port}", **headers})
    answer = connection.getresponse()
    body = answer.read().decode()
    connection.close()
    return answer.status, dict(answer.getheaders()), body


def test_a_trader_is_signed_in_and_sees_their_own_deals(tool, page):
    page.goto(tool.url)
    expect(page.get_by_text("Signed in as <b>terry</b>")).to_be_visible()  # a name is never run as code
    expect(page.get_by_text("Only the deals of TRADER ONE")).to_be_visible()
    expect(page.get_by_role("table", name="Position")).to_contain_text("NG_NYMEX")
    assert page.url == f"{tool.url}/"
    (session,) = page.context.cookies()
    assert (session["httpOnly"], session["sameSite"]) == (True, "Lax")


def test_signing_out_ends_the_session(tool, page):
    page.goto(tool.url)
    expect(page.get_by_text("Signed in as")).to_be_visible()
    (session,) = page.context.cookies()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="You are signed out")).to_be_visible()
    assert _ask(tool, Cookie=f"{session['name']}={session['value']}")[0] == 401
    page.get_by_role("link", name="Sign in again").click()
    expect(page.get_by_text("Signed in as")).to_be_visible()


def _name_page(page, name):
    with page.expect_response(lambda answer: answer.request.method == "PUT") as saved:
        page.get_by_label("Page name").fill(name)
    return saved.value.status


def test_a_persons_pages_follow_them_and_are_nobody_elses(tool, browser, company):
    def signed_in(user):
        company.user = user
        page = browser.new_context().new_page()
        page.goto(tool.url)
        expect(page.get_by_role("button", name="+ New page")).to_be_visible()
        return page

    first = signed_in("terry")
    assert _name_page(first, "Morning") == 200
    first.reload()
    assert _name_page(first, "Gas") == 200
    assert first.evaluate("localStorage.length") == 0
    elsewhere, other = signed_in("terry"), signed_in("sam")
    expect(elsewhere.get_by_role("button", name="Gas")).to_be_visible()
    expect(other.get_by_role("button", name="Page 1")).to_be_visible()
    # The first window does not know of this change, so it must not undo it
    assert _name_page(elsewhere, "Oil") == 200
    assert _name_page(first, "Power") == 409
    expect(first.get_by_text("changed in another window")).to_be_visible()
    first.reload()
    expect(first.get_by_role("button", name="Oil")).to_be_visible()
    for each in (first, elsewhere, other):
        each.context.close()


def test_pages_that_cannot_be_read_do_not_hide_the_figures_and_are_not_replaced(tool, page):
    page.goto(tool.url)
    assert _name_page(page, "Gas") == 200
    (file,) = tool.pages.iterdir()
    file.write_text("{")
    page.reload()
    expect(page.get_by_text("Your pages could not be loaded")).to_be_visible()
    expect(page.get_by_role("table", name="Position")).to_be_visible()
    page.get_by_label("Page name").fill("New")
    page.wait_for_timeout(600)
    assert file.read_text() == "{"


def test_a_failed_save_is_tried_again(tool, page):
    page.goto(tool.url)
    page.route("**/pages", lambda route: route.abort())
    page.get_by_label("Page name").fill("Gas")
    expect(page.get_by_text("not saved yet")).to_be_visible()
    page.unroute("**/pages")
    expect(page.get_by_text("not saved yet")).to_be_hidden(timeout=8000)
    page.reload()
    expect(page.get_by_role("button", name="Gas")).to_be_visible()


def test_pages_need_a_session_and_access(tool, page, company):
    assert _ask(tool, path="/pages")[0] == _ask(tool, "PUT", "/pages")[0] == 401
    company.user = "mallory"
    page.goto(tool.url)
    expect(page.get_by_role("alert")).to_contain_text("Your user ID is mallory")
    (session,) = page.context.cookies()
    cookie = f"{session['name']}={session['value']}"
    assert _ask(tool, path="/pages", Cookie=cookie)[0] == 403
    assert _ask(tool, "PUT", "/pages", Cookie=cookie, **{"Content-Length": "0"})[0] == 403
    assert _ask(tool, "PUT", "/pages", Cookie=cookie, **{"Content-Length": "9999999"})[0] == 413
    assert not tool.pages.exists()


def test_someone_without_access_sees_no_figures(tool, page, company):
    company.user = "mallory"
    page.goto(tool.url)
    expect(page.get_by_role("alert")).to_contain_text("Your user ID is mallory")
    expect(page.get_by_role("table", name="Position")).to_be_hidden()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()


def test_taking_someone_off_the_list_works_at_once(tool, page):
    page.goto(tool.url)
    expect(page.get_by_role("table", name="Position")).to_be_visible()
    tool.people.write_text("{}")
    expect(page.get_by_role("alert")).to_contain_text("not been given any positions", timeout=8000)
    tool.people.write_text('{"sam": "wrong"}')
    expect(page.get_by_role("alert")).to_contain_text("cannot be read", timeout=8000)
    expect(page.get_by_role("alert")).not_to_contain_text("sam")


def test_the_company_can_refuse(tool, page, company):
    company.user = ""
    page.goto(tool.url)
    expect(page.get_by_role("heading", name="Not signed in")).to_be_visible()


def test_a_session_that_is_over_is_renewed_without_a_click(tool, page):
    page.goto(tool.url)
    expect(page.get_by_role("table", name="Position")).to_be_visible()
    before = page.context.cookies()[0]["value"]
    with page.expect_event("framenavigated", timeout=8000):
        page.context.clear_cookies()
    expect(page.get_by_text("Signed in as")).to_be_visible()
    assert page.context.cookies()[0]["value"] != before


@pytest.mark.parametrize("cookie", ["", "position=made-up", "position-start=x", 'position="', "\x7f=;;"])
def test_no_figures_without_a_session(tool, cookie):
    status, _, body = _ask(tool, Cookie=cookie)
    assert (status, body) == (401, '{"problem": "Sign in again"}')
    status, headers, _ = _ask(tool, path="/", Cookie=cookie)
    assert (status, headers["Location"]) == (302, "/sign-in")


@pytest.mark.parametrize(
    "method,path,status",
    [("POST", "/figures", 401), ("POST", "/page.css", 405), ("GET", "/sign-out", 404), ("GET", "/auth/callback", 403)],
)
def test_nothing_else_is_answered(tool, method, path, status):
    assert _ask(tool, method, path)[0] == status


def test_only_its_own_address_is_answered(tool):
    assert _ask(tool, Host="other-site.example")[0] == 403


def test_with_https_the_cookies_are_only_sent_there(company):
    env = {"OIDC_ISSUER": company.issuer, "OIDC_CLIENT_ID": "position-tool"}
    reply = SignIn("https://positions.example.com", env).answer("GET", "/sign-in", {}, "")
    assert reply
    cookie = dict(reply.headers)["Set-Cookie"]
    assert cookie.startswith("__Host-position-start=")
    assert "; Secure" in cookie


@pytest.mark.parametrize(
    "address",
    ["http://positions.example.com", "positions.example.com", "https://a.example/tool", "https://u@a.example"],
)
def test_an_unsafe_address_is_refused(address):
    with pytest.raises(ValueError):
        SignIn(address, {"OIDC_ISSUER": "https://idp.example", "OIDC_CLIENT_ID": "c"})


def test_without_sign_in_no_other_computer_is_answered():
    with pytest.raises(ValueError):
        make_server(0, lambda asked, user_id: {}, None, "0.0.0.0")


@pytest.mark.parametrize(
    "extra", [["--public-url", "https://a.example"], ["--people", "p"], ["--listen", "0.0.0.0"], ["--pages", "p"]]
)
def test_options_that_do_not_go_together_are_refused(extra, capsys):
    with pytest.raises(SystemExit):
        main(["--deals", "d", "--serve", "0", *extra])
    assert "--public-url" in capsys.readouterr().err


def test_it_does_not_start_without_the_companys_settings(monkeypatch, capsys):
    monkeypatch.delenv("OIDC_ISSUER", raising=False)
    options = ["--deals", "d", "--serve", "0", "--people", str(EXAMPLES / "people.json")]
    assert main([*options, "--public-url", "https://a.example"]) == 1
    assert "OIDC_ISSUER" in capsys.readouterr().err
