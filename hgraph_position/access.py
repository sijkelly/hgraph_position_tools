"""Says whose deals each person may see (pure)."""

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from hgraph_position.deals import Deal, LeftOut
from hgraph_position.risk import Risk

__all__ = ("EVERYTHING", "Access", "NoAccess", "read_people", "seen_by")


@dataclass(frozen=True, kw_only=True)
class Access:
    """:param traders: Whose deals, by the trader's name on the deal.  ``None`` for all, also those without one."""

    traders: frozenset[str] | None


EVERYTHING = Access(traders=None)


class NoAccess(Exception):
    """Somebody is signed in, but has not been given any deals to see.  The message can be shown."""


def read_people(data: Any) -> dict[str, Access]:
    """Read who may see what, by user ID.

    :raises ValueError: If any of it is wrong: nobody is shown more than was meant.
    """
    if not isinstance(data, dict):
        raise ValueError("The people file must be an object with an entry for each user ID")
    people = {}
    for user_id, entry in data.items():
        if entry == {"everything": True}:
            people[user_id] = EVERYTHING
            continue
        names = entry.get("traders") if isinstance(entry, dict) and set(entry) == {"traders"} else None
        if (
            not isinstance(names, list)
            or not names
            or not all(isinstance(name, str) and name.strip() for name in names)
        ):
            raise ValueError(f'{user_id} needs either "traders", a list of names, or "everything": true')
        people[user_id] = Access(traders=frozenset(name.strip() for name in names))
    return people


def seen_by(
    access: Access,
    deals: Sequence[Deal],
    left_out: Sequence[LeftOut],
    risks: Mapping[str, Risk],
    cancelled: frozenset[str],
) -> tuple[Sequence[Deal], Sequence[LeftOut], Mapping[str, Risk], list[str]]:
    """Return the deals, the messages left out and the risks that a person may see, and warnings for them.

    What cannot be read does not say whose it is, so it is only counted, not named, for someone who may not see all.
    """
    if access.traders is None:
        return deals, left_out, risks, []
    mine = [deal for deal in deals if deal.trader in access.traders]
    references = {deal.reference for deal in mine}
    warnings = [f"No deal has the trader {name}" for name in sorted(access.traders - {deal.trader for deal in deals})]
    known = {deal.reference for deal in deals} | cancelled
    unknown = {each.reference for each in left_out} | {reference for reference in risks if reference not in known}
    if unknown:
        warnings.append(f"Deals missing or not readable, which may be yours: {len(unknown)}")
    return mine, [], {reference: risk for reference, risk in risks.items() if reference in references}, warnings
