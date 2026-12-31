"""Reads what each underlying is worth now (pure)."""

import math
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

__all__ = ("Price", "read_prices")


@dataclass(frozen=True, kw_only=True)
class Price:
    """
    :param price: For any month without one of its own, or ``None``.
    :param months: By month, as ``2027-01``.
    :param lot: How much of the unit is one lot, or ``None`` if it is not traded in lots.
    """

    unit: str
    currency: str
    price: float | None = None
    months: Mapping[str, float] = field(default_factory=dict)
    lot: float | None = None

    def for_month(self, month: str) -> float | None:
        return self.months.get(month, self.price)


def _number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"The {what} is not a number")
    return float(value)


def read_prices(data: Any) -> dict[str, Price]:
    """:raises ValueError: If any of it is wrong: a price is never guessed or skipped."""
    if not isinstance(data, dict):
        raise ValueError("Prices must be an object with an entry for each underlying")
    prices = {}
    for underlying, entry in data.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("months", {}), dict):
            raise ValueError(f"The entry for {underlying} is not an object")
        if unknown := set(entry) - {"unit", "currency", "price", "months", "lot"}:
            raise ValueError(f"The entry for {underlying} has unknown names: {', '.join(sorted(unknown))}")
        if not all(isinstance(entry.get(name), str) and entry[name] for name in ("unit", "currency")):
            raise ValueError(f"The entry for {underlying} needs a unit and a currency")
        months = entry.get("months", {})
        for month in months:
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
                raise ValueError(f"'{month}' for {underlying} is not a month such as 2027-01")
        lot = None if entry.get("lot") is None else _number(entry["lot"], f"lot of {underlying}")
        if lot is not None and lot <= 0:
            raise ValueError(f"The lot of {underlying} must be above zero")
        prices[underlying] = Price(
            unit=entry["unit"],
            currency=entry["currency"],
            price=None if entry.get("price") is None else _number(entry["price"], f"price of {underlying}"),
            months={month: _number(value, f"price of {underlying} in {month}") for month, value in months.items()},
            lot=lot,
        )
    return prices
