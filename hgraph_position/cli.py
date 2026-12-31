"""
Prints the position and profit or loss of a file of deals, or shows it in a browser with ``--serve``:
``hgraph-position --deals ... --prices ...``.
"""

import argparse
import json
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Sequence

from hgraph_position.book import book, totals
from hgraph_position.deals import Deal, LeftOut, read_deals
from hgraph_position.feed import Feed, kafka_topic
from hgraph_position.grid import grids
from hgraph_position.journal import Journal
from hgraph_position.pivot import read_layout
from hgraph_position.prices import Price, read_prices
from hgraph_position.risk import Risk, Risks
from hgraph_position.server import make_server

__all__ = ("figures", "main", "read_risks")


def _read(
    deals: Path, prices: Path, book_field: str
) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], frozenset[str], dict[str, Price]]:
    found = deals.stat()
    return *_read_deals(deals, found.st_mtime_ns, found.st_size, book_field), read_prices(
        json.loads(prices.read_text("utf-8"))
    )


@lru_cache(maxsize=1)
def _read_deals(
    path: Path, _changed_at: int, _size: int, book_field: str
) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], frozenset[str]]:
    """Read the file only when it has changed, since it grows with every deal."""
    # Not splitlines, which also splits at characters that a name may hold
    return read_deals(path.read_text("utf-8", errors="replace").split("\n"), book_field)


@lru_cache(maxsize=1)
def _read_risks(path: Path, _changed_at: int, _size: int) -> Risks:
    risks = Risks()
    risks.add(path.read_text("utf-8", errors="replace").split("\n"))
    return risks


def read_risks(path: Path) -> Risks:
    """Read a file of risk messages, one a line, if it has changed."""
    found = path.stat()
    return _read_risks(path, found.st_mtime_ns, found.st_size)


def figures(
    deals_file: Path,
    prices_file: Path,
    day: date | None = None,
    asked: Mapping[str, str] = MappingProxyType({}),
    book_field: str = "",
    risks: Mapping[str, Risk] = MappingProxyType({}),
) -> dict[str, Any]:
    """Read both files again and return what the screen shows.

    :param day: Today if it is not given.
    :param asked: How the trader has arranged the position: see :func:`hgraph_position.pivot.read_layout`.
    :param risks: The latest risk of each deal, by its reference.
    """
    layout = read_layout(asked)
    deals, left_out, cancelled, prices = _read(deals_file, prices_file, book_field)
    return grids(deals, left_out, prices, day or date.today(), layout, risks, cancelled)


def _serve(options: argparse.Namespace) -> int:
    feeds = []
    received = Risks()
    if options.kafka:
        options.deals.touch()
        feeds.append(Feed(lambda: kafka_topic(options.kafka, options.topic), Journal(options.deals).add))
    if options.risk_topic:
        # Not kept in a file: a restart reads the topic again, and old revaluations are of no use
        feeds.append(Feed(lambda: kafka_topic(options.kafka, options.risk_topic), received.add, what="risk figures"))
    for feed in feeds:
        feed.start()

    def shown(asked: Mapping[str, str]) -> dict[str, Any]:
        # Before anything is read, so that they are never too hopeful
        warnings = [feed.warning for feed in feeds if feed.warning]
        risks = read_risks(options.risk) if options.risk else received
        found = figures(options.deals, options.prices, options.as_of, asked, options.book_field, risks.latest())
        if risks.unread:
            warnings.append(f"{risks.unread} risk messages could not be read")
        return {**found, "warning": ". ".join(warnings)}

    with make_server(options.serve, shown) as server:
        print(f"Open http://localhost:{server.server_port} (Ctrl+C to stop)", flush=True)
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
    parser.add_argument("--prices", type=Path, required=True, help="JSON file of what each underlying is worth")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Day to work it out for (default: today)")
    parser.add_argument("--serve", type=int, metavar="PORT", help="Show it at this port on this computer instead")
    parser.add_argument("--book-field", default="", help="Which of a deal's extraFields is its book, to group by it")
    parser.add_argument("--kafka", metavar="HOST:PORT", help="Receive deals from here and add them to the deals file")
    parser.add_argument("--topic", help="The Kafka topic the deals arrive on")
    risk = parser.add_mutually_exclusive_group()
    risk.add_argument("--risk", type=Path, help="The ETRM's risk of each deal, one JSON message a line")
    risk.add_argument("--risk-topic", help="The Kafka topic that risk arrives on instead")
    options = parser.parse_args(arguments)
    if bool(options.kafka) != bool(options.topic) or (options.kafka and options.serve is None):
        parser.error("--kafka, --topic and --serve go together")
    if options.risk and options.serve is None:
        parser.error("--risk is only shown with --serve")
    if options.risk_topic and not options.kafka:
        parser.error("--risk-topic needs --kafka")
    if options.serve is not None:
        return _serve(options)
    try:
        deals, left_out, _, prices = _read(options.deals, options.prices, options.book_field)
    except (OSError, ValueError) as exc:
        print(f"Could not read the files: {exc}", file=sys.stderr)
        return 1

    rows = book(deals, prices, f"{options.as_of or date.today():%Y-%m}")
    print(f"{'Underlying':<24}{'Month':<9}{'Position':>14} {'Unit':<7}{'Price':>10}{'Profit':>14}")
    for row in rows:
        for cell in row.cells:
            now = "" if cell.price is None else f"{cell.price:,.4f}"
            profit = cell.why if cell.profit is None else f"{cell.profit:>+14,.0f} {row.currency}"
            print(f"{row.underlying:<24}{cell.month:<9}{cell.amount:>+14,.0f} {row.unit:<7}{now:>10}{profit:>14}")
    for currency, (total, missing) in totals(rows).items():
        note = f", without {missing} lines that have no profit figure" if missing else ""
        print(f"Total {total:+,.0f} {currency}{note}")
    for each in left_out:
        print(f"Left out: {each.reference}. {each.reason}")
    for deal in deals:
        if not deal.in_position:
            print(f"Left out: {deal.reference}. Options are only in the risk figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
