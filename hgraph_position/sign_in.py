"""
Signs people in with the company's own identity provider.

The sign-in itself is the ``hgraph_sign_in`` package from ``hgraph_platform_tools``, which our other products use too.
This gives it its addresses and its cookies here.
"""

from dataclasses import dataclass
from html import escape
from http.cookies import CookieError, SimpleCookie
from typing import Mapping
from urllib.parse import urlsplit

from hgraph_sign_in import BrowserSignIn, Person, TokenError, TokenServiceError, sign_in_from_env

__all__ = ("Reply", "SignIn")

_START, _BACK, _OUT, _SIGNED_OUT = "/sign-in", "/auth/callback", "/sign-out", "/signed-out"


@dataclass(frozen=True, kw_only=True)
class Reply:
    status: int
    headers: tuple[tuple[str, str], ...] = ()
    body: str = ""


def _page(title: str, text: str, link: str, address: str) -> str:
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8" /><title>{escape(title)}</title>'
        f'<link rel="icon" href="data:," /><link rel="stylesheet" href="/page.css" /></head><body><main>'
        f'<h1>{escape(title)}</h1><p>{escape(text)}</p><p><a href="{escape(address)}">{escape(link)}</a></p>'
        "</main></body></html>"
    )


class SignIn:
    """
    :param public_url: Where people open the tool, such as ``https://positions.example.com``.
    :raises ValueError: If that address is not safe to sign in at, or the provider's settings are incomplete.
    """

    def __init__(self, public_url: str, env: Mapping[str, str] | None = None):
        url = urlsplit(public_url)
        on_this_computer = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")
        if not url.netloc or not (url.scheme == "https" or on_this_computer):
            raise ValueError("The public address must start with https://, except on localhost")
        if url.path not in ("", "/") or url.query or url.fragment or "@" in url.netloc:
            raise ValueError("The public address must have nothing after the host and port")
        home = f"{url.scheme}://{url.netloc}"
        self.host = url.netloc.lower()
        self._secure = url.scheme == "https"
        # With this prefix a browser refuses the cookie from any other site, even one on the same domain
        prefix = "__Host-" if self._secure else ""
        self._session, self._started = f"{prefix}position", f"{prefix}position-start"
        self._company: BrowserSignIn = sign_in_from_env(
            redirect_uri=home + _BACK, signed_out_uri=home + _SIGNED_OUT, env=env
        )

    def person(self, cookies: str) -> Person | None:
        """Return who sent these cookies, or ``None`` if they have to sign in."""
        session = self._read(cookies, self._session)
        return self._company.person(session) if session else None

    def answer(self, method: str, path: str, query: Mapping[str, str], cookies: str) -> Reply | None:
        """Answer a request that has to do with signing in, or return ``None`` for any other."""
        if (method, path) == ("POST", _OUT):  # not a link, so that no other site can do it
            address = self._company.end(self._read(cookies, self._session))
            return Reply(status=303, headers=(("Location", address), self._forget(self._session)))
        if method != "GET":
            return None
        if path == _SIGNED_OUT:
            return Reply(status=200, body=_page("You are signed out", "", "Sign in again", f"{_START}?ask=1"))
        try:
            if path == _START:
                address, state = self._company.begin(ask_again="ask" in query)
                return Reply(
                    status=302, headers=(("Location", address), self._keep(self._started, state, "; Max-Age=600"))
                )
            if path == _BACK:
                session = self._company.complete(query, self._read(cookies, self._started))
                headers = (("Location", "/"), self._keep(self._session, session), self._forget(self._started))
                return Reply(status=302, headers=headers)
        except TokenError as exc:
            text = f"You could not be signed in: {exc}."
            return Reply(status=403, body=_page("Not signed in", text, "Try again", f"{_START}?ask=1"))
        except TokenServiceError:
            text = "Your company's sign-in service is not answering."
            return Reply(status=503, body=_page("Not signed in", text, "Try again", _START))
        return None

    def to_sign_in(self) -> Reply:
        return Reply(status=302, headers=(("Location", _START),))

    def _read(self, cookies: str, name: str) -> str:
        try:
            found = SimpleCookie(cookies).get(name)
        except CookieError:
            return ""
        return found.value if found else ""

    def _keep(self, name: str, value: str, more: str = "") -> tuple[str, str]:
        secure = "; Secure" if self._secure else ""
        return "Set-Cookie", f"{name}={value}; Path=/; HttpOnly; SameSite=Lax{secure}{more}"

    def _forget(self, name: str) -> tuple[str, str]:
        return self._keep(name, "", "; Max-Age=0")
