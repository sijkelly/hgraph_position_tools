"""
Serves the screen to a browser.

Without sign-in it listens on 127.0.0.1 and answers only requests addressed to this computer: another web site open in
the same browser cannot read the book.  With it, nobody sees a figure before the company's provider says who they are.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping
from urllib.parse import parse_qsl, urlsplit

from hgraph_position.access import NoAccess

if TYPE_CHECKING:  # only installed where people sign in
    from hgraph_position.sign_in import Reply, SignIn

__all__ = ("make_server",)

_HTML = "text/html; charset=utf-8"
_PAGES = {
    "/": ("page.html", _HTML),
    "/page.css": ("page.css", "text/css; charset=utf-8"),
    **{
        f"/{name}": (name, "text/javascript; charset=utf-8")
        for name in ("page.js", "elements.js", "pages.js", "pivot.js")
    },
}


def make_server(
    port: int,
    figures: Callable[[Mapping[str, str], str | None], dict[str, Any]],
    sign_in: "SignIn | None" = None,
    listen: str = "127.0.0.1",
) -> ThreadingHTTPServer:
    """
    :param port: 0 for any that is free.
    :param figures: Works out what to show for the query of each request and the user ID of who asks, which is ``None``
        without sign-in.  A ``ValueError``, ``OSError`` or ``NoAccess`` is shown on the screen.
    :param listen: The address to listen on.  Any but this computer's own needs sign-in.
    """
    if sign_in is None and listen != "127.0.0.1":
        raise ValueError("Without sign-in, only this computer may be answered")

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def do_GET(self) -> None:
            self._answer("GET")

        def do_POST(self) -> None:
            self._answer("POST")

        def _answer(self, method: str) -> None:
            here, asked = server.server_port, urlsplit(self.path)
            hosts = (sign_in.host,) if sign_in else (f"127.0.0.1:{here}", f"localhost:{here}")
            if self.headers.get("Host", "").lower() not in hosts:
                where = f"at {sign_in.host}" if sign_in else "on the computer it runs on"
                return self._send(403, "text/plain", f"Open this {where}".encode())
            query, user_id, signed_in = dict(parse_qsl(asked.query)), None, {}
            if sign_in:
                cookies = self.headers.get("Cookie", "")
                if reply := sign_in.answer(method, asked.path, query, cookies):
                    return self._reply(reply)
                if asked.path in ("/", "/figures"):
                    person = sign_in.person(cookies)
                    if person is None and asked.path == "/":
                        return self._reply(sign_in.to_sign_in())
                    if person is None:
                        return self._json(401, {"problem": "Sign in again"})
                    user_id, signed_in = person.user_id, {"signed_in": person.name}
            if method != "GET":
                self._send(405, "text/plain", b"Not allowed")
            elif asked.path == "/figures":
                try:
                    status, answer = 200, figures(query, user_id)
                except NoAccess as exc:
                    status, answer = 403, {"problem": str(exc)}
                except (OSError, ValueError) as exc:
                    status, answer = 500, {"problem": str(exc)}
                self._json(status, {**answer, **signed_in})
            elif asked.path in _PAGES:
                name, kind = _PAGES[asked.path]
                self._send(200, kind, files(__package__).joinpath("screen", name).read_bytes())
            else:
                self._send(404, "text/plain", b"Not found")

        def _reply(self, reply: "Reply") -> None:
            self._send(reply.status, _HTML, reply.body.encode(), reply.headers)

        def _json(self, status: int, answer: Mapping[str, Any]) -> None:
            self._send(status, "application/json", json.dumps(answer).encode())

        def _send(self, status: int, kind: str, body: bytes, more: Iterable[tuple[str, str]] = ()) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src data:; frame-ancestors 'none'")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in more:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            """Say nothing for each request: the screen asks every few seconds."""

    server = ThreadingHTTPServer((listen, port), Handler)
    return server
