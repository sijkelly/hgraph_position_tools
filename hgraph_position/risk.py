"""
Reads the risk and profit of each deal, which the ETRM works out and sends after each revaluation.

Nothing is worked out here.  A revaluation replaces the one before, so only the latest of each deal is held.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Mapping

from hgraph_position.fields import month, number, text

__all__ = ("VALUES", "Risk", "RiskFigure", "Risks", "read_risk")

VALUES = ("delta", "gamma", "vega", "theta", "profit")


@dataclass(frozen=True, kw_only=True)
class RiskFigure:
    """
    :param underlying: What the ETRM hedges it with, which may not be the deal's own index.
    :param values: By name in :data:`VALUES`: those that were sent.
    """

    underlying: str
    month: str
    values: Mapping[str, float]


@dataclass(frozen=True, kw_only=True)
class Risk:
    """The risk and profit of one version of a deal.

    :param unit: What delta and gamma are in.
    :param currency: What vega, theta and profit are in.
    :param problem: Why the message cannot be used, or empty.
    """

    reference: str
    version: int
    as_of: datetime
    unit: str = ""
    currency: str = ""
    figures: tuple[RiskFigure, ...] = ()
    problem: str = ""


def _as_of(message: Mapping[str, Any]) -> datetime:
    try:
        found = datetime.fromisoformat(text(message, "asOf"))
    except ValueError:
        raise ValueError("Its asOf is not a time") from None
    if found.tzinfo is None:
        raise ValueError("Its asOf has no time zone")
    return found


def _figure(entry: Mapping[str, Any]) -> RiskFigure:
    return RiskFigure(
        underlying=text(entry, "underlying"),
        month=month(text(entry, "month")),
        values={name: number(entry, name) for name in VALUES if entry.get(name) is not None},
    )


def _figures(message: Mapping[str, Any]) -> list[Any]:
    found = message.get("figures")
    if not isinstance(found, list):
        raise ValueError("It has no list of figures")
    return found


def read_risk(message: Mapping[str, Any]) -> Risk:
    """:raises ValueError: If it does not say which deal it is of, or when.  Anything else wrong is its ``problem``."""
    reference, version, as_of = text(message, "reference"), int(number(message, "version")), _as_of(message)
    try:
        return Risk(
            reference=reference,
            version=version,
            as_of=as_of,
            unit=text(message, "unit"),
            currency=text(message, "currency"),
            figures=tuple(_figure(entry) for entry in _figures(message)),
        )
    except (ValueError, AttributeError, TypeError) as exc:
        problem = str(exc)
    return Risk(reference=reference, version=version, as_of=as_of, problem=problem)


class Risks:
    """The latest risk of each deal.  One thread may add while others read."""

    def __init__(self) -> None:
        self._latest: dict[str, Risk] = {}
        self._unread = 0

    @property
    def unread(self) -> int:
        """How many messages did not say which deal they were of, or when."""
        return self._unread

    def latest(self) -> dict[str, Risk]:
        return self._latest.copy()

    def add(self, messages: Iterable[str | bytes]) -> None:
        """Take messages in any order: of one deal, the latest version counts, and of that the latest time."""
        for each in messages:
            if not each.strip():
                continue
            try:
                found = read_risk(json.loads(each))
            except (ValueError, AttributeError, TypeError):
                self._unread += 1
                continue
            held = self._latest.get(found.reference)
            if held is None or (held.version, held.as_of) <= (found.version, found.as_of):
                self._latest[found.reference] = found
