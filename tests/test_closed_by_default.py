"""Nothing about the book is answered to somebody who has not signed in.

The addresses are found in the code, so a new one is checked without anybody having to remember.
"""

import ast
import http.client
import threading
from pathlib import Path

import pytest

from hgraph_position import server, sign_in

# Adding to this shows it to anyone: only for the screen's own files, which hold no figures, and for signing in
OPEN = {name for name in server._PAGES if name != "/"} | {"/signed-out"}
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


def _addresses():
    """Every text in the server's code that could be an address."""
    found = set(server._PAGES)
    for module in (server, sign_in):
        tree = ast.parse(Path(str(module.__file__)).read_text(encoding="utf-8"))
        texts = {
            node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        found |= {text for text in texts if text.startswith("/") and text.isascii() and not set(text) & set(" \n<>?")}
    assert {"/", "/figures"} <= found
    return sorted(found)


@pytest.fixture
def ask(monkeypatch):
    """Ask for something without having signed in.  The company's provider cannot be reached."""
    monkeypatch.setenv("OIDC_ISSUER", "http://localhost:1")
    monkeypatch.setenv("OIDC_CLIENT_ID", "position-tool")
    company = sign_in.SignIn("https://positions.example")
    running = server.make_server(0, lambda query, user_id: {"rows": ["a deal"]}, company)
    thread = threading.Thread(target=running.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()

    def _ask(method, path):
        connection = http.client.HTTPConnection("127.0.0.1", running.server_port)
        connection.request(method, path, headers={"Host": "positions.example"})
        answer = connection.getresponse()
        body = answer.read()
        connection.close()
        return answer.status, body

    yield _ask
    running.shutdown()
    thread.join()
    running.server_close()


@pytest.mark.parametrize("method", METHODS)
def test_nothing_is_answered_without_a_session(ask, method):
    answers = {path: ask(method, path) for path in _addresses()}
    assert {path for path, (status, _body) in answers.items() if status == 200} == (OPEN if method == "GET" else set())
    assert not any(b"a deal" in body for _status, body in answers.values())
