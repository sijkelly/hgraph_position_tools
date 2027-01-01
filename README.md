# hgraph_position_tools

A trader's position tool: the position, risk and profit of the book, arranged as each trader likes.

It is separate from the order management system (`hgraph_platform_tools` and `hgraph_oms_ui`), which follows an order
from the client's request to execution and then hands it off.

## What it does today

It reads deals, and the risk and profit that the ETRM worked out for each, and adds them up in a grid that each trader
arranges like a pivot table in a browser. **It works out none of these figures itself.** It reads its files again every
few seconds, or receives both from Kafka.

```bash
uv sync --python 3.12 --extra dev
uv run --no-sync hgraph-position --deals examples/deals.jsonl --lots examples/lots.json \
  --risk examples/risk.jsonl --limits examples/limits.json --serve 8020
```

- **Deals** are the messages the order management system sends to a customer's ETRM, one a line. `docs/etrm.md` in
  `hgraph_platform_tools` describes them. Nothing here depends on which ETRM that is, and an export of a customer's
  whole book in the same form works too. `examples/deals.jsonl` was made by the order management system from made-up
  trades.
- **Risk and profit** are what the ETRM worked out for each deal. See below.
- Without `--serve` it prints the position instead.
- **It answers only the computer it runs on**, unless people sign in with their company. See below.
- **Lots** say how large one lot is, and in which unit. An underlying without one shows in its own unit.
- The latest version of a deal counts, repeats are ignored and a cancelled deal is gone.
- Months that are over are left out. Different units and currencies are never added together.

## Arranging the position

- **Rows** are any of underlying, book, trader, portfolio, counterparty, type and deal, one inside another. Months,
  quarters, books, traders or types go **across**. Drag the groups and the rows, or use their arrows.
- Each **page** remembers its own layout. Whoever signs in finds their pages on any computer. Without sign-in they are
  only in that browser.
- Only one underlying in one unit is ever added up. Anything else shows as "Mixed": open the row to see its parts.
- A deal without a trader, for example, is under "Not given". Which of `extraFields` holds the book is the customer's
  choice, so name it: `--book-field "OMS Book"` for the examples.

## Signing in with the company

With `--public-url`, everybody signs in with their company's own identity provider (Microsoft Entra ID, Okta,
Keycloak...), and sees only what the people file gives them:

```bash
pip install "hgraph-position-tools[sign-in]"
OIDC_ISSUER=https://login.example.com OIDC_CLIENT_ID=position-tool OIDC_CLIENT_SECRET=... \
  hgraph-position --deals book.jsonl --serve 8020 --public-url https://positions.example.com --people people.json
```

- The company registers the tool at its provider as a **web application**, with `<public URL>/auth/callback` to come back
  to and `<public URL>/signed-out` after signing out. `docs/sign-in.md` in `hgraph_platform_tools` says what else each
  provider needs, and which other settings there are, such as `OIDC_USER_CLAIM` and `OIDC_SCOPE`. The order management
  system uses the same provider and the same code, so people sign in once for both.
- **The people file** gives each user ID the traders whose deals they see, by the name on the deals, or everything:
  `{"terry@example.com": {"traders": ["TRADER ONE"]}, "sam@example.com": {"everything": true}}`. It is read each time, so
  a change works at once. Someone who is not in it is told their user ID and sees no figures.
- Deals that cannot be read do not say whose they are. Whoever sees only some traders is told how many there are, not
  which.
- Someone whose company account is switched off is out within five minutes, if the provider gives refresh tokens
  (`OIDC_SCOPE="openid profile offline_access"` at many).
- **Each person's pages** are kept in the folder `pages` beside the deals file, or in `--pages FOLDER`, one file a person.
  They hold names from the deals, so protect and back them up like the deals. Changes made in two windows at once are
  never mixed: the second is told to reload. Pages made in a browser before signing in are not carried over.
- The tool speaks plain HTTP. Put it behind a web server that adds HTTPS and passes the `Host` header on unchanged. If
  that is on another computer, or this runs in a container, add `--listen 0.0.0.0`, and let nothing else reach the port.
- Tried with Keycloak. Not yet with Entra ID, Okta or Auth0.

## Risk and profit from the ETRM

A page can show delta, gamma, vega, theta or profit instead of the position. **The ETRM works them out and this tool only adds
them up.** It needs one JSON message for each deal, futures and swaps too, after each revaluation:

```json
{
  "asOf": "2026-12-31T15:30:00Z", "reference": "ORD-6-F1", "version": 1, "currency": "USD", "unit": "MMBTU",
  "figures": [
    {"underlying": "NG_NYMEX", "month": "2027-02", "delta": 22000, "gamma": 52000, "vega": 2900, "theta": -410,
     "profit": 1500}
  ]
}
```

- `reference` and `version` are the deal's, and `asOf` is when it was revalued, with a time zone.
- `delta` is in `unit`, and `gamma` is how much delta changes when the price goes up by 1. `vega` is `currency` for one
  volatility point, and `theta` is `currency` for one day. `profit` is `currency`
  made since the deal was done, below zero for a loss. All are for the whole deal, with our side's sign.
- Vega, theta and profit have a total for each currency. It says how many deals are missing from it.
- `underlying` is what the risk is hedged with, so that swaps, futures and options on one thing add up.
- A new message replaces the last. Figures for another version of a deal are not used, and a deal with none shows as
  "Waiting", never as nothing. An option is only in these figures, not in the position.
- They come from a file with `--risk`, or live with `--risk-topic NAME` beside `--kafka`. Nothing keeps a copy of the
  topic, so it must hold the latest message of every deal: use the reference as the key and let Kafka compact it.
- `examples/risk.jsonl` is made up.

## Limits on delta

`--limits limits.json` says how far delta may go, either way, in any one month. Every page then shows which limits are
close (from 80%) or reached. It stops nobody from trading.

```json
[
  {"underlying": "NG_NYMEX", "unit": "lots", "each_month": 50, "months": {"2027-02": 30}},
  {"trader": "TRADER ONE", "underlying": "NG_NYMEX", "unit": "MMBTU", "each_month": 200000}
]
```

- A limit is on one trader, by the name on the deals, or on the whole book if it names none. `months` gives the months
  that differ. `unit` is the one the ETRM sends delta in, or `lots` if the lots file has the underlying.
- Whoever sees only some traders is shown the limits of those traders, not those of the whole book.
- Deals without a delta are counted beside the limits, since a limit may then be closer than it looks. An underlying with
  no limit is named.
- The file is read each time, so a change works at once. If any of it is wrong, the screen says so and shows no figures.

## Receiving deals live

```bash
uv run --no-sync hgraph-position --deals book.jsonl --lots lots.json --serve 8020 \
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
- A broker on another computer is only used with sign-in and encryption, because every deal that arrives is believed. Set
  `KAFKA_SECURITY_PROTOCOL=SASL_SSL` with `KAFKA_SASL_MECHANISM`, `KAFKA_SASL_USERNAME` and `KAFKA_SASL_PASSWORD`, or
  `SSL` with `KAFKA_SSL_CERTFILE` and `KAFKA_SSL_KEYFILE`; and `KAFKA_SSL_CAFILE` if the broker's certificate is from the
  company's own authority. The [platform's guide](https://github.com/sijkelly/hgraph_platform_tools/blob/main/docs/kafka.md)
  says more, and what to ask the customer's Kafka team for.
- Only one copy may write to a deals file.

## How large a book

Tried with made-up deals on a cloud computer with 4 processors, with a new deal arriving each second:

| Open deals | 30 traders, each seeing their own deals | 3 more, seeing the whole book |
|---|---|---|
| 10,000 | 0.03 s for an answer | 0.3 s |
| 50,000 | 0.9 s | 8 s |

Drawing comes on top of that. With 10,000 deals, one person who sees the whole book waits up to 1 s after most changes to a
page, and 3 s if it lists every deal. A new deal is read on its own, without reading the rest of the file again.

## Not covered yet

- Other figures, such as rho or today's profit alone, and limits on anything but delta
- Months that are over, also in the profit
- Options in the position: named as left out
- Peak and off-peak power over more than one month: named as left out

## Folders

| Folder | What |
|---|---|
| `hgraph_position/` | `deals.py` reads deals, `lots.py` reads lot sizes, `risk.py` reads the ETRM's risk and profit, `fields.py` helps them, `limits.py` compares delta with the limits, `pivot.py` adds everything up as it is arranged, `grid.py` names what is missing, `server.py` and `screen/` show them, `sign_in.py` signs people in, `access.py` says whose deals they see, `page_store.py` keeps their pages, `feed.py` receives deals, `journal.py` keeps them, `cli.py` starts it |
| `history/` | The two pull requests this began as, whole, with the order management system's profit screens |
