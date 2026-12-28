"""One household state from the states of several persons, for the presence rules."""

from __future__ import annotations

from collections.abc import Mapping

HOME = "home"
NOT_HOME = "not_home"
UNKNOWN = "unknown"
_NO_STATE = {"", UNKNOWN, "unavailable"}


def is_known(state: str) -> bool:
    """Whether a household state says where the people are."""
    return state.casefold() not in _NO_STATE


def household_state(persons: Mapping[str, str | None]) -> tuple[str, list[str]]:
    """The common state of ``persons`` (entity id -> state, None = missing) and who is unknown.

    One person: that person's state. Several: ``home`` when anyone is home; ``unknown`` when nobody
    is home but somebody's state is not known; the zone when all are in the same one; else ``not_home``.
    """
    unknown = [entity for entity, state in persons.items() if (state or "").casefold() in _NO_STATE]
    states = [state or UNKNOWN for state in persons.values()]
    if len(states) == 1:
        return states[0], unknown
    folded = {state.casefold() for state in states}
    if HOME in folded:
        return HOME, unknown
    if unknown or not states:
        return UNKNOWN, unknown
    return (states[0] if len(folded) == 1 else NOT_HOME), unknown
