"""Presence rules: switch the profile when the household state of the chosen persons changes."""

from __future__ import annotations

from homeassistant.core import Event, callback
from homeassistant.helpers.event import async_call_later

from .engine.household import household_state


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
                if len(self.data.settings.person_entities) > 1:
                    source += f"; household changed from '{before}' to '{household}'"
                if self._household_changed(before, household, source):
                    return
            elif household == "unknown" and unknown != unknown_before:
                self.log(f"Presence: nobody is home and the state of {', '.join(unknown)} is not known; profile unchanged")
        self.hass.async_create_task(self.async_evaluate())

    def _household_changed(self, before: str, household: str, change: str) -> bool:
        """Apply the matching rule; True when one switches the profile now or after its delay."""
        self._cancel_presence_timer()  # a new state replaces a pending switch
        matching = [r for r in self.data.settings.presence_rules if r.state.casefold() == household.casefold()
                    and (not r.from_state or r.from_state.casefold() == before.casefold())]
        if not matching:
            unknown = self._household[1]
            why = f"; state of {', '.join(unknown)} is not known" if household == "unknown" and unknown else ""
            self.log(f"Presence: {change}{why}; no rule matches, profile unchanged")
            return False
        matching.sort(key=lambda r: not r.from_state)  # a rule with a "from" is more specific
        rule = matching[0]
        source = f"presence rule: {change}"
        delay = self.data.settings.feature("presence_delay")
        if rule.delay is not None:
            minutes = int(rule.delay)
        else:
            minutes = int(delay["minutes"]) if delay["enabled"] and household.casefold() != "home" else 0
        if minutes > 0:
            self.log(f"{source}; switching to '{rule.profile}' in {minutes} min unless it changes back")
            # A plain lambda would run in the executor (off the event loop), where
            # async_create_task is not allowed; a @callback runs on the loop.
            @callback
            def _fire(_now) -> None:
                self.hass.async_create_task(self._presence_fire(rule.profile, source, household))

            self._presence_cancel = async_call_later(self.hass, minutes * 60, _fire)
        else:
            self.hass.async_create_task(self.async_set_profile(rule.profile, source))
        return True

    async def _presence_fire(self, profile: str, source: str, expected_state: str) -> None:
        self._presence_cancel = None
        if self._read_household()[0].casefold() == expected_state.casefold():
            await self.async_set_profile(profile, source + " (kept for the delay)")
