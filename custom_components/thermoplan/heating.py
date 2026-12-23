"""Heating detection and the daily heating statistics."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN

from .model import MAX_STATS_DAYS, RoomConfig
from .runtime import local_now


class HeatingStatsMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def _heating_signal(self, room: RoomConfig) -> str | None:
        """"heating" or "idle" from the real thermostat behind Better Thermostat (read only), None if unknown.

        Uses its state or hvac_action, else the valve opening in the attribute `level` (0 to 1, as Homematic IP
        reports; its `valve` attribute is something else and stays at 4 even when the valve is closed).
        """
        if not (room.real_enabled and room.real_entity):
            return None
        state = self.hass.states.get(room.real_entity)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        attrs = state.attributes
        if state.state == "heating" or attrs.get("hvac_action") == "heating":
            return "heating"
        known = "hvac_action" in attrs
        try:
            return "heating" if float(attrs["level"]) > 0 else "idle"
        except (KeyError, TypeError, ValueError):
            return "idle" if known else None

    def _is_heating(self, room: RoomConfig) -> bool:
        signal = self._heating_signal(room)
        if signal is not None:
            return signal == "heating"
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is None or state.state in (STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            action = state.attributes.get("hvac_action")
            if action is not None:
                if action == "heating":
                    return True
                continue
            try:
                if float(state.attributes["temperature"]) >= float(state.attributes["current_temperature"]) + 1:
                    return True
            except (KeyError, TypeError, ValueError):
                continue
        return False

    async def _record_stats(self, now: datetime) -> None:
        """Add the time since the last look to today's heating minutes of every room that was heating."""
        day = now.date().isoformat()
        changed = False
        for room in self.rooms.values():
            rt = self.runtime[room.id]
            if rt.stat_at is not None and rt.stat_heating:
                minutes = min((now - rt.stat_at).total_seconds() / 60, 5.0)
                if minutes > 0:
                    days = self.data.stats.setdefault(room.id, {})
                    days[day] = round(days.get(day, 0.0) + minutes, 2)
                    changed = True
            rt.stat_at, rt.stat_heating = now, self._is_heating(room)
        self._stats_unsaved |= changed
        if changed and (self._stats_saved is None or now - self._stats_saved >= timedelta(minutes=10)):
            self._stats_saved = now
            for days in self.data.stats.values():
                for old in sorted(days)[:-MAX_STATS_DAYS]:
                    del days[old]
            self._stats_unsaved = False
            await self._store.async_save(self.data)

    def heating_minutes_today(self, room_id: str) -> float:
        return self.data.stats.get(room_id, {}).get(local_now().date().isoformat(), 0.0)

    async def async_save_stats(self, _event: object = None) -> None:
        """Save the minutes since the last periodic save, before a reload or shutdown.

        Only when there are any: while a restore adds rooms one by one, each reload has already dropped the
        history of the rooms still to come from memory, and saving would drop it from the store too.
        """
        if self._stats_unsaved:
            self._stats_unsaved = False
            await self._store.async_save(self.data)

    async def async_merge_stats(self, room_id: str, days: dict[str, float]) -> None:
        """Fill in days (from the recorder) that have no number yet; today is left to the live recording."""
        if room_id not in self.rooms:
            return
        today = local_now().date().isoformat()
        mine = self.data.stats.setdefault(room_id, {})
        for day, minutes in days.items():
            if day < today and day not in mine:
                mine[day] = round(float(minutes), 2)
        self.data.stats_seeded = True
        await self._store.async_save(self.data)
