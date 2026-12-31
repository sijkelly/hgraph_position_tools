"""
Serves the screen to a browser on this computer only.

There is no sign-in yet, so it listens on 127.0.0.1 and answers only requests addressed to this computer: another web
site open in the same browser cannot read the book.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import Any, Callable

__all__ = ("make_server",)

_PAGES = {
    "/": ("page.html", "text/html; charset=utf-8"),
    "/page.css": ("page.css", "text/css; charset=utf-8"),
    "/page.js": ("page.js", "text/javascript; charset=utf-8"),
}


def make_server(port: int, figures: Callable[[], dict[str, Any]]) -> ThreadingHTTPServer:
    """
    :param port: 0 for any that is free.
    :param figures: Works out what to show, on every request.  A ``ValueError`` or ``OSError`` is shown on the screen.
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            here = server.server_port
            if self.headers.get("Host") not in (f"127.0.0.1:{here}", f"localhost:{here}"):
                self._send(403, "text/plain", b"Open this on the computer it runs on")
            elif self.path == "/figures":
                try:
                    status, answer = 200, figures()
                except (OSError, ValueError) as exc:
                    status, answer = 500, {"problem": str(exc)}
                self._send(status, "application/json", json.dumps(answer).encode())
            elif self.path in _PAGES:
                name, kind = _PAGES[self.path]
                self._send(200, kind, files(__package__).joinpath("screen", name).read_bytes())
            else:
                self._send(404, "text/plain", b"Not found")

        def _send(self, status: int, kind: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src data:; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            """Say nothing for each request: the screen asks every few seconds."""

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server
