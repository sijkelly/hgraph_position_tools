import json
from datetime import date
from pathlib import Path

import pytest

from hgraph_position.cli import figures, main

EXAMPLES = Path(__file__).parents[1] / "examples"


def test_the_example(capsys):
    files = ["--deals", str(EXAMPLES / "deals.jsonl"), "--lots", str(EXAMPLES / "lots.json")]
    assert main([*files, "--as-of", "2026-12-31"]) == 0
    printed = capsys.readouterr().out
    january = next(line for line in printed.splitlines() if line.startswith("NG_NYMEX") and "2027-01" in line)
    # 20,000 bought, 5,000 sold and 10,000 bought, in lots of 10,000
    assert january.split() == ["NG_NYMEX", "2027-01", "+2.5", "lots"]
    assert "Left out: ORD-6-F1. An option" in printed


def test_a_missing_file_is_said_plainly(capsys, tmp_path):
    assert main(["--deals", str(tmp_path / "none"), "--lots", str(EXAMPLES / "lots.json")]) == 1
    assert "Could not read the files" in capsys.readouterr().err


def test_limits_need_delta(capsys):
    with pytest.raises(SystemExit):
        main(["--deals", "d", "--limits", "l", "--serve", "0"])
    assert "--limits needs the delta" in capsys.readouterr().err


@pytest.mark.parametrize(
    "extra",
    [["--risk", "r"], ["--risk-topic", "r", "--serve", "0"], ["--risk", "r", "--risk-topic", "r", "--serve", "0"]],
)
def test_risk_options_that_do_not_go_together_are_refused(extra, capsys):
    with pytest.raises(SystemExit):
        main(["--deals", "d", *extra])
    assert "--risk" in capsys.readouterr().err


@pytest.mark.parametrize(
    "settings,problem",
    [
        ({}, "could send false messages"),
        ({"KAFKA_SECURITY_PROTOCOL": "SSL", "KAFKA_SSL_CERTFILE": "/secrets/a.pem"}, "needs KAFKA_SSL_KEYFILE"),
    ],
)
def test_it_does_not_start_with_a_broker_that_anybody_could_write_to(tmp_path, monkeypatch, capsys, settings, problem):
    for name in ("LOCAL_DEMO", "KAFKA_SECURITY_PROTOCOL", "KAFKA_SASL_USERNAME", "KAFKA_SASL_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    deals = str(tmp_path / "deals.jsonl")
    assert main(["--deals", deals, "--serve", "0", "--kafka", "broker.example:9092", "--topic", "deals"]) == 1
    told = capsys.readouterr().err
    assert problem in told and "/secrets" not in told


def _deal(reference, version=1):
    return json.dumps(
        {
            "action": "new",
            "reference": reference,
            "version": version,
            "buySell": "Buy",
            "index": "GAS",
            "contractMonth": "2027-01",
            "totalQuantity": version * 10,
            "totalQuantityUnit": "MMBTU",
        }
    )


@pytest.mark.parametrize(
    "then,total,left_out",
    [
        (f"{_deal('A')}\n{_deal('B')}\n", 20, []),  # one more
        (f"{_deal('A')}\n{_deal('A', 2)}", 20, []),  # a change, with no end to its line yet
        (f"{_deal('B', 3)}\n{_deal('C')}\n{_deal('D')}\n", 50, []),  # another file, and longer
        (f"{_deal('B')}\n", 10, []),
        (f"{_deal('A')}\n{{\n", 10, ["Line 2"]),
        ("", None, []),
    ],
)
def test_a_file_that_grows_or_is_replaced_is_read_right(tmp_path, then, total, left_out):
    file = tmp_path / "deals.jsonl"
    for content in (f"{_deal('A')}\n", then, then + "\n" if then else "\n\n"):
        file.write_text(content)
        shown = figures(file, None, date(2026, 12, 31))
    assert [line["total"]["amount"] for line in shown["position"]["lines"]] == ([] if total is None else [total])
    assert [each["reference"] for each in shown["left_out"]] == left_out
