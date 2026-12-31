# hgraph_position_tools

A trader's position tool: the net position and the profit or loss of the book, by underlying and delivery month.

It is separate from the order management system (`hgraph_platform_tools` and `hgraph_oms_ui`), which follows an order
from the client's request to execution and then hands it off.

## What it does today

It reads deals and prices from files and prints the position and profit. It has no screen and no live feed yet.

```bash
uv sync --python 3.12 --extra dev
uv run --no-sync hgraph-position --deals examples/deals.jsonl --prices examples/prices.json --as-of 2026-12-31
```

- **Deals** are the messages the order management system sends to a customer's ETRM, one a line. `docs/etrm.md` in
  `hgraph_platform_tools` describes them. Nothing here depends on which ETRM that is, and an export of a customer's
  whole book in the same form works too. `examples/deals.jsonl` was made by the order management system from made-up
  trades.
- **Prices** say what each underlying is worth, for all months or for one. A price must be in the deal's unit and
  currency, and one that is missing shows as "No price", never as a profit of nothing.
- The latest version of a deal counts, repeats are ignored and a cancelled deal is gone.
- Months that are over are left out. Different units and currencies are never added together.

## Not covered yet

- Options: named as left out
- Peak and off-peak power over more than one month: named as left out
- Profit on deals priced against an index: in the position, without a profit
- Today's change on its own, discounting, fees, and splits by trader or portfolio

## Folders

| Folder | What |
|---|---|
| `hgraph_position/` | `deals.py` reads deals, `prices.py` reads prices, `book.py` works out the figures, `cli.py` prints them |
| `screens/` | The profit and loss grid moved from the order management system, for the screen to come. It does not run here |
| `history/` | The two pull requests that code came from, whole |
