from pathlib import Path

import pytest

from hgraph_position.cli import main
from hgraph_position.prices import read_prices

EXAMPLES = Path(__file__).parents[1] / "examples"


def test_the_example(capsys):
    files = ["--deals", str(EXAMPLES / "deals.jsonl"), "--prices", str(EXAMPLES / "prices.json")]
    assert main([*files, "--as-of", "2026-12-31"]) == 0
    printed = capsys.readouterr().out
    january = next(line for line in printed.splitlines() if line.startswith("NG_NYMEX") and "2027-01" in line)
    # 20,000 bought at 3.41, 5,000 sold at 3.60 and 10,000 bought at 3.50, now worth 3.60
    assert january.split() == ["NG_NYMEX", "2027-01", "+25,000", "MMBTU", "3.6000", "+4,800", "USD"]
    assert "without 2 lines" in printed
    assert "Left out: ORD-6-F1" in printed


def test_a_missing_file_is_said_plainly(capsys, tmp_path):
    assert main(["--deals", str(tmp_path / "none"), "--prices", str(EXAMPLES / "prices.json")]) == 1
    assert "Could not read the files" in capsys.readouterr().err


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"GAS": 3.5},
        {"GAS": {"unit": "MMBTU", "price": 3.5}},
        {"GAS": {"unit": "MMBTU", "currency": "USD", "price": "3.5"}},
        {"GAS": {"unit": "MMBTU", "currency": "USD", "months": {"Jan 27": 3.5}}},
        {"GAS": {"unit": "MMBTU", "currency": "USD", "prise": 3.5}},
    ],
)
def test_wrong_prices_are_refused(data):
    with pytest.raises(ValueError):
        read_prices(data)


@pytest.mark.parametrize(
    "extra",
    [["--risk", "r"], ["--risk-topic", "r", "--serve", "0"], ["--risk", "r", "--risk-topic", "r", "--serve", "0"]],
)
def test_risk_options_that_do_not_go_together_are_refused(extra, capsys):
    with pytest.raises(SystemExit):
        main(["--deals", "d", "--prices", "p", *extra])
    assert "--risk" in capsys.readouterr().err
