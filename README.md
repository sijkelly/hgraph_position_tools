# hgraph_position_tools

A trader's position tool: the net position and the profit or loss of the book, by underlying and delivery month.

It is separate from the order management system (`hgraph_platform_tools` and `hgraph_oms_ui`), which follows an order
from the client's request to execution and then hands it off.

## What it does today

It reads deals and prices from files and shows two grids in a browser: the position in lots, and the profit or loss.
Underlyings are down the side and 12 months run across. There is no live feed yet: it reads the files again every few
seconds.

```bash
uv sync --python 3.12 --extra dev
uv run --no-sync hgraph-position --deals examples/deals.jsonl --prices examples/prices.json --serve 8020
```

- **Deals** are the messages the order management system sends to a customer's ETRM, one a line. `docs/etrm.md` in
  `hgraph_platform_tools` describes them. Nothing here depends on which ETRM that is, and an export of a customer's
  whole book in the same form works too. `examples/deals.jsonl` was made by the order management system from made-up
  trades.
- Without `--serve` it prints the figures instead.
- **It answers only the computer it runs on**, because it has no sign-in yet.
- **Prices** say what each underlying is worth, for all months or for one. A price must be in the deal's unit and
  currency, and one that is missing shows as "No price", never as a profit of nothing. `lot` is the size of one lot;
  without it a position shows in its own unit.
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
| `hgraph_position/` | `deals.py` reads deals, `prices.py` reads prices, `book.py` works out the figures, `grid.py` lays them out, `server.py` and `screen/` show them, `cli.py` starts it |
| `history/` | The two pull requests this began as, whole, with the order management system's profit screens |
