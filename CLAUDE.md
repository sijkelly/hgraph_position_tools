# hgraph_position_tools

The trader's position tool. `README.md` says what it does and what is missing.

- It is a product of its own: never import from `hgraph_oms` or `hgraph_api`. Deals come in as messages.
- No ETRM and no AI vendor is hard-wired. Say "the ETRM", never a product's name.
- Rules live in pure functions. `cli.py` is the only module that reads deals, lot sizes, risk and limits from files,
  `journal.py` the only one that writes deals, and `page_store.py` the only one that keeps people's pages.
- The screen only draws: every sum is in `pivot.py` or `limits.py`, with tests. It sets names as text, never as HTML.
- The tool does no pricing. The ETRM sends the risk and profit of each deal, and the tool adds it up.
- Never guess: what cannot be counted or valued is named, with the reason, and is never shown as zero.
- Nothing is answered without the company's sign-in, except to the same computer. `tests/test_closed_by_default.py`
  finds every address in the code and fails if a new one is open; never add to its list to make it pass.
- Every module declares `__all__`. Tests are pytest functions, not classes.
- This repository is public: no secrets, customer data or real deals.
- Work on a branch and open a pull request with one purpose. These must pass, and CI runs them:

```bash
uv sync --extra dev
uv run --no-sync playwright install chromium  # once, or set CHROMIUM_PATH
# TEST_KAFKA=localhost:9092 adds the tests that need a broker; CI sets it
uv run --no-sync black --check . && uv run --no-sync mypy && uv run --no-sync pytest -q
```
