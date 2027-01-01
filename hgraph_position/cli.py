"""
Prints the position of a file of deals, or shows it in a browser with ``--serve``, where its risk and profit are too:
``hgraph-position --deals ... --lots ...``.
"""

import argparse
import json
import sys
import threading
from datetime import date
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from hgraph_position.access import EVERYTHING, Access, NoAccess, read_people, seen_by
from hgraph_position.deals import Deal, Deals, LeftOut
from hgraph_position.feed import Feed, kafka_topic
from hgraph_position.grid import grid
from hgraph_position.journal import Journal
from hgraph_position.limits import check_limits, read_limits
from hgraph_position.lots import Lot, read_lots
from hgraph_position.page_store import PageStore
from hgraph_position.pivot import read_layout
from hgraph_position.risk import Risk, Risks
from hgraph_position.server import make_server

__all__ = ("figures", "main", "read_risks")


# People ask at the same time.  One reads a file that has changed, and the others wait for it
_reading = threading.Lock()


def _read(
    deals: Path, lots: Path | None, book_field: str
) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], frozenset[str], dict[str, Lot]]:
    found = deals.stat()
    sizes = read_lots(json.loads(lots.read_text("utf-8"))) if lots else {}
    with _reading:
        return *_read_deals(deals, found.st_mtime_ns, found.st_size, book_field), sizes


@lru_cache(maxsize=1)
def _deals_file(_path: Path, book_field: str) -> "_DealsFile":
    return _DealsFile(book_field)


@lru_cache(maxsize=1)
def _read_deals(
    path: Path, _changed_at: int, _size: int, book_field: str
) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], frozenset[str]]:
    """Read the file only when it has changed."""
    return _deals_file(path, book_field).read(path.read_bytes())


class _DealsFile:
    """Reads only what was added to a file since the last time, as it grows with every deal."""

    def __init__(self, book_field: str) -> None:
        self._book_field = book_field
        self._deals = Deals(book_field)
        self._data = b""

    def read(self, data: bytes) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], frozenset[str]]:
        # Otherwise it was replaced, or its last line may have been only half written
        if not (self._data.endswith(b"\n") and data.startswith(self._data)):
            self._deals, self._data = Deals(self._book_field), b""
        # Not splitlines, which also splits at characters that a name may hold
        lines = data[len(self._data) :].decode("utf-8", errors="replace").split("\n")
        self._deals.add(lines[:-1] if lines[-1] == "" else lines)
        self._data = data
        return self._deals.now()


@lru_cache(maxsize=1)
def _read_risks(path: Path, _changed_at: int, _size: int) -> Risks:
    risks = Risks()
    risks.add(path.read_text("utf-8", errors="replace").split("\n"))
    return risks


def read_risks(path: Path) -> Risks:
    """Read a file of risk messages, one a line, if it has changed."""
    found = path.stat()
    with _reading:
        return _read_risks(path, found.st_mtime_ns, found.st_size)


def figures(
    deals_file: Path,
    lots_file: Path | None,
    day: date | None = None,
    asked: Mapping[str, str] = MappingProxyType({}),
    book_field: str = "",
    risks: Mapping[str, Risk] = MappingProxyType({}),
    access: Access = EVERYTHING,
    limits_file: Path | None = None,
) -> dict[str, Any]:
    """Read the files again and return what the screen shows.

    :param day: Today if it is not given.
    :param asked: How the trader has arranged the position: see :func:`hgraph_position.pivot.read_layout`.  With
        ``within``, the limits that are not close are listed too.
    :param risks: The latest risk of each deal, by its reference.
    :param access: Whose deals to count.
    :param limits_file: The limits on delta.  Without it, none are shown.
    """
    layout = read_layout(asked)
    deals, left_out, cancelled, lots = _read(deals_file, lots_file, book_field)
    seen, unread, seen_risks, warnings = seen_by(access, deals, left_out, risks, cancelled)
    day = day or date.today()
    shown = grid(seen, unread, lots, day, layout, seen_risks, cancelled)
    limits = None
    if limits_file:
        read = read_limits(json.loads(limits_file.read_text("utf-8")), lots)
        limits = check_limits(read, deals, left_out, risks, cancelled, lots, day, access, "within" in asked)
    sees = "" if access.traders is None else ", ".join(sorted(access.traders))
    return {**shown, "sees": sees, "warning": ". ".join(warnings), "limits": limits}


def _access(people: Path | None, user_id: str | None) -> Access:
    """Look a person up in the file as it is now, so that taking somebody out of it works at once."""
    if people is None:
        return EVERYTHING
    try:
        found = read_people(json.loads(people.read_text("utf-8"))).get(user_id or "")
    except (OSError, ValueError) as exc:
        print(f"Nobody can see anything until {people} is put right: {exc}", file=sys.stderr)  # it names people
        raise NoAccess("The list of who may see what cannot be read, so nothing is shown") from exc
    if found is None:
        raise NoAccess(f"You have not been given any positions to see. Your user ID is {user_id}")
    return found


def _serve(options: argparse.Namespace) -> int:
    sign_in = None
    if options.public_url:
        try:
            from hgraph_position.sign_in import SignIn

            sign_in = SignIn(options.public_url)
            read_people(json.loads(options.people.read_text("utf-8")))
        except ImportError:
            print('Sign-in is not installed: pip install "hgraph-position-tools[sign-in]"', file=sys.stderr)
            return 1
        except (OSError, ValueError) as exc:
            print(f"Sign-in is not set up: {exc}", file=sys.stderr)
            return 1
    feeds = []
    received = Risks()
    if options.kafka:
        try:
            from hgraph_sign_in.kafka import kafka_sign_in

            # Now, as no later try would put the settings right
            connection = {"bootstrap_servers": options.kafka.split(","), **kafka_sign_in(options.kafka)}
        except ImportError:
            print('Kafka is not installed: pip install "hgraph-position-tools[kafka]"', file=sys.stderr)
            return 1
        except RuntimeError as exc:
            print(f"Kafka is not set up: {exc}", file=sys.stderr)
            return 1
        options.deals.touch()
        feeds.append(Feed(lambda: kafka_topic(connection, options.topic), Journal(options.deals).add))
    if options.risk_topic:
        # Not kept in a file: a restart reads the topic again, and old revaluations are of no use
        feeds.append(
            Feed(lambda: kafka_topic(connection, options.risk_topic), received.add, what="risk and profit figures")
        )
    for feed in feeds:
        feed.start()

    def shown(asked: Mapping[str, str], user_id: str | None) -> dict[str, Any]:
        access = _access(options.people, user_id)
        # Before anything is read, so that they are never too hopeful
        warnings = [feed.warning for feed in feeds if feed.warning]
        risks = read_risks(options.risk) if options.risk else received
        found = figures(
            options.deals,
            options.lots,
            options.as_of,
            asked,
            options.book_field,
            risks.latest(),
            access,
            options.limits,
        )
        if found["warning"]:
            warnings.append(found["warning"])
        if risks.unread:
            warnings.append(f"{risks.unread} risk and profit messages could not be read")
        return {**found, "warning": ". ".join(warnings)}

    pages = None
    if sign_in:
        folder = options.pages or options.deals.parent / "pages"
        pages = PageStore(folder, lambda user_id: _access(options.people, user_id))
    with make_server(options.serve, shown, sign_in, options.listen, pages) as server:
        print(f"Open {options.public_url or f'http://localhost:{server.server_port}'} (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            for feed in feeds:
                feed.stop()
    return 0


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hgraph-position", description=__doc__)
    parser.add_argument("--deals", type=Path, required=True, help="Deal requests, one JSON message a line")
    parser.add_argument("--lots", type=Path, help="JSON file of the lot size of each underlying that is traded in lots")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Day to work it out for (default: today)")
    parser.add_argument("--serve", type=int, metavar="PORT", help="Show it in a browser at this port instead")
    parser.add_argument("--public-url", metavar="URL", help="Make people sign in with the company, at this address")
    parser.add_argument("--people", type=Path, help="JSON file of whose deals each person who signs in may see")
    parser.add_argument(
        "--pages",
        type=Path,
        metavar="FOLDER",
        help="Keep the pages of whoever signs in here (default: pages, beside the deals)",
    )
    parser.add_argument("--listen", default="127.0.0.1", metavar="ADDRESS", help="Listen here (default: this computer)")
    parser.add_argument("--book-field", default="", help="Which of a deal's extraFields is its book, to group by it")
    parser.add_argument(
        "--kafka",
        metavar="HOST:PORT",
        help="Receive deals from here and add them to the deals file (see the README for how to sign in to it)",
    )
    parser.add_argument("--topic", help="The Kafka topic the deals arrive on")
    risk = parser.add_mutually_exclusive_group()
    risk.add_argument("--risk", type=Path, help="The ETRM's risk and profit of each deal, one JSON message a line")
    risk.add_argument("--risk-topic", help="The Kafka topic that they arrive on instead")
    parser.add_argument(
        "--limits", type=Path, help="JSON file of how far delta may go in a month, to warn when it is close"
    )
    options = parser.parse_args(arguments)
    if bool(options.kafka) != bool(options.topic) or (options.kafka and options.serve is None):
        parser.error("--kafka, --topic and --serve go together")
    if bool(options.public_url) != bool(options.people) or (options.public_url and options.serve is None):
        parser.error("--public-url, --people and --serve go together")
    if options.pages and not options.public_url:
        parser.error("--pages needs --public-url: without sign-in, the browser keeps them")
    if options.listen != "127.0.0.1" and not options.public_url:
        parser.error("--listen needs --public-url: without sign-in, only this computer may be answered")
    if options.risk and options.serve is None:
        parser.error("--risk is only shown with --serve")
    if options.limits and not (options.risk or options.risk_topic):
        parser.error("--limits needs the delta that the ETRM sends: --risk or --risk-topic")
    if options.risk_topic and not options.kafka:
        parser.error("--risk-topic needs --kafka")
    if options.serve is not None:
        return _serve(options)
    try:
        deals, left_out, _, lots = _read(options.deals, options.lots, options.book_field)
    except (OSError, ValueError) as exc:
        print(f"Could not read the files: {exc}", file=sys.stderr)
        return 1

    shown = grid(deals, left_out, lots, options.as_of or date.today())
    columns = shown["position"]["columns"]
    print(f"{'Underlying':<24}{'Month':<9}{'Position':>14} Unit")
    for line in shown["position"]["lines"]:
        for column, cell in zip(columns, line["cells"]):
            if cell and cell["amount"] is None:
                print(f"{line['path'][0]:<24}{column:<9}{cell['label']:>14} {cell['why']}")
            elif cell:
                print(f"{line['path'][0]:<24}{column:<9}{cell['amount']:>+14,.1f} {cell['unit']}")
    for each in shown["left_out"]:
        print(f"Left out: {each['reference']}. {each['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
