"""Presence rules: switch the profile when the household state of the chosen persons changes.

The last known household state and a waiting delayed switch are stored (``State.presence``), so a
restart or reload neither loses a change nor takes the first state after it for one.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from math import ceil

from homeassistant.core import Event, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .engine.household import household_state, is_known
from .model import PresenceRule


class PresenceMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def _cancel_presence_timer(self) -> None:
        if self._presence_cancel is not None:
            self._presence_cancel()
            self._presence_cancel = None

    def _read_household(self) -> tuple[str, list[str]]:
        """Current common state of the chosen persons and the ones whose state is not known."""
        states = {entity: self.hass.states.get(entity) for entity in self.data.settings.person_entities}
        return household_state({entity: state.state if state else None for entity, state in states.items()})

    # --- what is remembered across restarts ---------------------------------

    def _last_household(self) -> str | None:
        """The last known household state; None when there is none for the persons chosen now."""
        stored = self.data.state.presence
        if not isinstance(stored, dict) or not isinstance(stored.get("state"), str):
            return None
        persons = stored.get("persons")
        if not isinstance(persons, list) or persons != sorted(self.data.settings.person_entities):
            return None
        return stored["state"]

    def _pending(self) -> tuple[str, datetime] | None:
        """The waiting switch: household state before it and since when the new state lasts."""
        pending = self.data.state.presence.get("pending")
        try:
            since = dt_util.parse_datetime(pending["since"])
            return (pending["from"], dt_util.as_utc(since)) if isinstance(pending["from"], str) and since else None
        except (KeyError, TypeError, ValueError):
            return None

    def _remember(self, household: str | None, pending_from: str | None = None) -> None:
        """Store the household state and, with ``pending_from``, that a delayed switch starts now."""
        presence = {} if household is None else {
            "persons": sorted(self.data.settings.person_entities),
            "state": household,
            "pending": None if pending_from is None else {
                "from": pending_from, "since": dt_util.utcnow().isoformat(timespec="seconds"),
            },
        }
        if presence != self.data.state.presence:
            self.data.state.presence = presence
            self.hass.async_create_task(self._store.async_save(self.data))

    @callback
    def _start_presence(self) -> None:
        """Compare with the state before the restart; persons not known yet are handled when they are."""
        self._household = self._read_household()
        if self._last_household() is None:
            self._remember(None)  # first start, or other persons were chosen
        household = self._household[0]
        if is_known(household):
            self._household_known(household, "", at_start=True)

    # --- changes --------------------------------------------------------------

    @callback
    def _other_changed(self, event: Event) -> None:
        entity_id = event.data["entity_id"]
        if entity_id in self.data.settings.person_entities:
            old = event.data.get("old_state")
            new = event.data["new_state"]
            if old is not None and new is not None and old.state == new.state:
                return  # only attributes changed (e.g. GPS position)
            before, unknown_before = self._household
            self._household = self._read_household()
            household, unknown = self._household
            if household != before:
                source = f"{entity_id} changed from '{old.state if old else 'unknown'}' to '{new.state if new else 'unknown'}'"
                if not is_known(household):
                    self._household_lost(source)
                elif self._household_known(household, source, was_known=is_known(before)):
                    return
            elif household == "unknown" and unknown != unknown_before:
                self.log(f"Presence: nobody is home and the state of {', '.join(unknown)} is not known; profile unchanged")
        self.hass.async_create_task(self.async_evaluate())

    def _household_lost(self, change: str) -> None:
        """Nobody is known to be home: drop a waiting switch, as if the change before it had not happened."""
        if self._presence_cancel is not None and (pending := self._pending()) is not None:
            self._remember(pending[0])  # so the same change counts again once the state is known
        self._cancel_presence_timer()
        self.log(f"Presence: {change}; state of {', '.join(self._household[1])} is not known, profile unchanged")

    def _household_known(self, household: str, change: str, at_start: bool = False, was_known: bool = True) -> bool:
        """Compare with the last known state; True when a rule switches the profile now or later."""
        last = self._last_household()
        if last is None:
            self._remember(household)
            if change:
                self.log(f"Presence: {change}; first known state, profile unchanged")
            return False
        if last.casefold() == household.casefold():
            if self._resume_pending(household):
                return True
            if change:
                self.log(f"Presence: {change}; nothing changed since the last known state, profile unchanged")
            return False
        moved = f"household changed from '{last}' to '{household}'"
        if at_start:
            change = f"{moved}; noticed at the start"
        elif len(self.data.settings.person_entities) > 1 or not was_known:
            change += f"; {moved}"
        return self._household_changed(last, household, change)

    def _resume_pending(self, household: str) -> bool:
        """Go on with a delayed switch from before the restart, with the rules as they are now."""
        if (pending := self._pending()) is None:
            return False
        before, since = pending
        match = self._matching_rule(before, household)
        if match is None:
            self._remember(household)
            return False
        rule, minutes = match
        passed = max(timedelta(0), dt_util.utcnow() - since)  # the clock may have been set back
        left = timedelta(minutes=minutes) - passed
        source = f"presence rule: household changed from '{before}' to '{household}'; continued after a restart"
        self._switch(rule, source, household, left.total_seconds())
        return True

    def _matching_rule(self, before: str, household: str) -> tuple[PresenceRule, int] | None:
        """The rule for this change and its delay in minutes."""
        matching = [r for r in self.data.settings.presence_rules if r.state.casefold() == household.casefold()
                    and (not r.from_state or r.from_state.casefold() == before.casefold())]
        if not matching:
            return None
        matching.sort(key=lambda r: not r.from_state)  # a rule with a "from" is more specific
        rule = matching[0]
        delay = self.data.settings.feature("presence_delay")
        if rule.delay is not None:
            return rule, int(rule.delay)
        return rule, int(delay["minutes"]) if delay["enabled"] and household.casefold() != "home" else 0

    def _household_changed(self, before: str, household: str, change: str) -> bool:
        """Apply the matching rule; True when one switches the profile now or after its delay."""
        self._cancel_presence_timer()  # a new state replaces a pending switch
        match = self._matching_rule(before, household)
        if match is None:
            self._remember(household)
            self.log(f"Presence: {change}; no rule matches, profile unchanged")
            return False
        rule, minutes = match
        if minutes > 0:
            self._remember(household, pending_from=before)
        self._switch(rule, f"presence rule: {change}", household, minutes * 60)
        return True

    def _switch(self, rule: PresenceRule, source: str, household: str, seconds: float) -> None:
        """Switch to the rule's profile, now or after ``seconds``."""
        self._cancel_presence_timer()
        if seconds <= 0:
            self.hass.async_create_task(self.async_set_profile(rule.profile, source))
            self._remember(household)
            return
        self.log(f"{source}; switching to '{rule.profile}' in {ceil(seconds / 60)} min unless it changes back")

        # A plain lambda would run in the executor (off the event loop), where
        # async_create_task is not allowed; a @callback runs on the loop.
        @callback
        def _fire(_now) -> None:
            self.hass.async_create_task(self._presence_fire(rule.profile, source, household))

        self._presence_cancel = async_call_later(self.hass, seconds, _fire)

    async def _presence_fire(self, profile: str, source: str, expected_state: str) -> None:
        self._presence_cancel = None
        if self._read_household()[0].casefold() == expected_state.casefold():
            self._remember(expected_state)
            await self.async_set_profile(profile, source + " (kept for the delay)")
