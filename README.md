# hgraph_position_tools

A trader's position tool: the net position and the profit or loss of the book, by underlying and delivery month.

It is separate from the order management system (`hgraph_platform_tools` and `hgraph_oms_ui`), which follows an order
from the client's request to execution and then hands it off.

## What it does today

It reads deals and prices from files and shows two grids in a browser: the position in lots, which each trader arranges
like a pivot table, and the profit or loss by underlying and month. It reads the files again every few seconds, and can keep the
deals file up to date from Kafka.

```bash
uv sync --python 3.12 --extra dev
uv run --no-sync hgraph-position --deals examples/deals.jsonl --prices examples/prices.json \
  --risk examples/risk.jsonl --serve 8020
```

- **Deals** are the messages the order management system sends to a customer's ETRM, one a line. `docs/etrm.md` in
  `hgraph_platform_tools` describes them. Nothing here depends on which ETRM that is, and an export of a customer's
  whole book in the same form works too. `examples/deals.jsonl` was made by the order management system from made-up
  trades.
- **Risk** is what the ETRM worked out for each deal. See below.
- Without `--serve` it prints the figures instead.
- **It answers only the computer it runs on**, because it has no sign-in yet.
- **Prices** say what each underlying is worth, for all months or for one. A price must be in the deal's unit and
  currency, and one that is missing shows as "No price", never as a profit of nothing. `lot` is the size of one lot;
  without it a position shows in its own unit.
- The latest version of a deal counts, repeats are ignored and a cancelled deal is gone.
- Months that are over are left out. Different units and currencies are never added together.

## Arranging the position

- **Rows** are any of underlying, book, trader, portfolio, counterparty, type and deal, one inside another. Months,
  quarters, books, traders or types go **across**. Drag the groups and the rows, or use their arrows.
- Each **page** remembers its own layout, in that browser only until there is a sign-in.
- Only one underlying in one unit is ever added up. Anything else shows as "Mixed": open the row to see its parts.
- A deal without a trader, for example, is under "Not given". Which of `extraFields` holds the book is the customer's
  choice, so name it: `--book-field "OMS Book"` for the examples.

## Risk from the ETRM

A page can show delta, gamma, vega or theta instead of the position. **The ETRM works them out and this tool only adds
them up.** It needs one JSON message for each deal, futures and swaps too, after each revaluation:

```json
{
  "asOf": "2026-12-31T15:30:00Z", "reference": "ORD-6-F1", "version": 1, "currency": "USD", "unit": "MMBTU",
  "figures": [
    {"underlying": "NG_NYMEX", "month": "2027-02", "delta": 22000, "gamma": 52000, "vega": 2900, "theta": -410}
  ]
}
```

- `reference` and `version` are the deal's, and `asOf` is when it was revalued, with a time zone.
- `delta` is in `unit`, and `gamma` is how much delta changes when the price goes up by 1. `vega` is `currency` for one
  volatility point, and `theta` is `currency` for one day. All are for the whole deal, with our side's sign.
- `underlying` is what the risk is hedged with, so that swaps, futures and options on one thing add up.
- A new message replaces the last. Risk for another version of a deal is not used, and a deal with none shows as
  "Waiting", never as nothing. An option is only in these figures, not in the position or the profit.
- They come from a file with `--risk`, or live with `--risk-topic NAME` beside `--kafka`. Nothing keeps a copy of the
  topic, so it must hold the latest message of every deal: use the reference as the key and let Kafka compact it.
- `examples/risk.jsonl` is made up.

## Receiving deals live

```bash
uv run --no-sync hgraph-position --deals book.jsonl --prices prices.json --serve 8020 \
  --kafka localhost:9092 --topic etrm.deals
```

**The ETRM side publishes each deal once it has processed it**: booked, changed or cancelled there, wherever it was
first entered. Each is one JSON message in the form above. It must hold the deal's whole terms, with the same
`reference` every time and a higher `version` after each change. That is a job for whatever already takes deals out of
the customer's ETRM. Do not use the topic the order management system sends its trades *to* the ETRM on: those have not
been processed yet, and the ETRM may refuse them.

- Every message is added to the deals file as it came, with all its details, before it is counted. Topics only keep
  messages for a while; that file is the book, so back it up.
- After a restart it reads the topic from its start and skips what it holds, so nothing is missed that the topic still
  has. The first time, the topic must hold the whole book, or the deals file must start with it.
- If deals stop arriving, the screen says so and keeps showing the last figures.
- It takes no broker sign-in or encryption yet, so the broker must be on a private network.
- Only one copy may write to a deals file.

## Not covered yet

- Other risk figures, such as rho, and limits on any of them
- Options in the position and the profit: named as left out
- Peak and off-peak power over more than one month: named as left out
- Profit on deals priced against an index: in the position, without a profit
- Today's change on its own, discounting, fees, and profit by trader or portfolio

## Folders

| Folder | What |
|---|---|
| `hgraph_position/` | `deals.py` reads deals, `prices.py` reads prices, `risk.py` reads the ETRM's risk, `fields.py` helps them, `book.py` works out the figures, `pivot.py` adds the position up as it is arranged, `grid.py` lays everything out, `server.py` and `screen/` show them, `feed.py` receives deals, `journal.py` keeps them, `cli.py` starts it |
| `history/` | The two pull requests this began as, whole, with the order management system's profit screens |
