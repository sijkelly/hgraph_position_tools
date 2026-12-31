"""
Prints the position and profit or loss of a file of deals, or shows it in a browser with ``--serve``:
``hgraph-position --deals ... --prices ...``.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from hgraph_position.book import book, totals
from hgraph_position.deals import Deal, LeftOut, read_deals
from hgraph_position.grid import grids
from hgraph_position.prices import Price, read_prices
from hgraph_position.server import make_server

__all__ = ("figures", "main")


def _read(deals: Path, prices: Path) -> tuple[tuple[Deal, ...], tuple[LeftOut, ...], dict[str, Price]]:
    return *read_deals(deals.read_text().splitlines()), read_prices(json.loads(prices.read_text()))


def figures(deals_file: Path, prices_file: Path, day: date | None = None) -> dict[str, Any]:
    """Read both files again and return what the screen shows, for today if no day is given."""
    deals, left_out, prices = _read(deals_file, prices_file)
    return grids(deals, left_out, prices, day or date.today())


def _serve(options: argparse.Namespace) -> int:
    with make_server(options.serve, lambda: figures(options.deals, options.prices, options.as_of)) as server:
        print(f"Open http://localhost:{server.server_port} (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hgraph-position", description=__doc__)
    parser.add_argument("--deals", type=Path, required=True, help="Deal requests, one JSON message a line")
    parser.add_argument("--prices", type=Path, required=True, help="JSON file of what each underlying is worth")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Day to work it out for (default: today)")
    parser.add_argument("--serve", type=int, metavar="PORT", help="Show it at this port on this computer instead")
    options = parser.parse_args(arguments)
    try:
        deals, left_out, prices = _read(options.deals, options.prices)
    except (OSError, ValueError) as exc:
        print(f"Could not read the files: {exc}", file=sys.stderr)
        return 1
    if options.serve is not None:
        return _serve(options)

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
    return 0


if __name__ == "__main__":
    sys.exit(main())
