"""Presence rules: switch the profile when the person entity changes."""

from __future__ import annotations



from homeassistant.core import Event, callback
from homeassistant.helpers.event import async_call_later




class PresenceMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def _cancel_presence_timer(self) -> None:
        if self._presence_cancel is not None:
            self._presence_cancel()
            self._presence_cancel = None

    @callback
    def _other_changed(self, event: Event) -> None:
        entity_id = event.data["entity_id"]
        new = event.data["new_state"]
        if entity_id == self.data.settings.person_entity and new is not None:
            old = event.data.get("old_state")
            if old is not None and old.state == new.state:
                return  # only attributes changed (e.g. GPS position)
            self._cancel_presence_timer()  # a new state replaces a pending switch
            before = old.state if old is not None else "unknown"
            matching = [r for r in self.data.settings.presence_rules if r.state.casefold() == new.state.casefold()
                        and (not r.from_state or r.from_state.casefold() == before.casefold())]
            matching.sort(key=lambda r: not r.from_state)  # a rule with a "from" is more specific
            if not matching:
                self.log(f"Presence: {entity_id} changed from '{before}' to '{new.state}'; no rule matches, profile unchanged")
            if matching:
                rule = matching[0]
                source = f"presence rule: {entity_id} changed from '{before}' to '{new.state}'"
                delay = self.data.settings.feature("presence_delay")
                if rule.delay is not None:
                    minutes = int(rule.delay)
                else:
                    minutes = int(delay["minutes"]) if delay["enabled"] and new.state.casefold() != "home" else 0
                if minutes > 0:
                    self.log(f"{source}; switching to '{rule.profile}' in {minutes} min unless it changes back")
                    # A plain lambda would run in the executor (off the event loop), where
                    # async_create_task is not allowed; a @callback runs on the loop.
                    @callback
                    def _fire(_now, profile=rule.profile, src=source, expected=new.state) -> None:
                        self.hass.async_create_task(self._presence_fire(profile, src, expected))

                    self._presence_cancel = async_call_later(self.hass, minutes * 60, _fire)
                else:
                    self.hass.async_create_task(self.async_set_profile(rule.profile, source))
                return
        self.hass.async_create_task(self.async_evaluate())

    async def _presence_fire(self, profile: str, source: str, expected_state: str) -> None:
        self._presence_cancel = None
        person = self.hass.states.get(self.data.settings.person_entity or "")
        if person is not None and person.state.casefold() == expected_state.casefold():
            await self.async_set_profile(profile, source + " (kept for the delay)")
