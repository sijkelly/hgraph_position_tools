"""Prints the position and profit or loss of a file of deals: ``hgraph-position --deals ... --prices ...``."""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Sequence

from hgraph_position.book import book, totals
from hgraph_position.deals import read_deals
from hgraph_position.prices import read_prices

__all__ = ("main",)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hgraph-position", description=__doc__)
    parser.add_argument("--deals", type=Path, required=True, help="Deal requests, one JSON message a line")
    parser.add_argument("--prices", type=Path, required=True, help="JSON file of what each underlying is worth")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today(), help="Day to work it out for")
    options = parser.parse_args(arguments)
    try:
        prices = read_prices(json.loads(options.prices.read_text()))
        deals, left_out = read_deals(options.deals.read_text().splitlines())
    except (OSError, ValueError) as exc:
        print(f"Could not read the files: {exc}", file=sys.stderr)
        return 1

    rows = book(deals, prices, f"{options.as_of:%Y-%m}")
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
