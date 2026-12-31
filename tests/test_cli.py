from pathlib import Path

import pytest

from hgraph_position.cli import main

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
