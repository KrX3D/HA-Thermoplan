"""Frost protection for rooms that are switched off or set very low."""

from __future__ import annotations

from datetime import datetime
from math import isfinite

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN

from .engine.decision import Decision, Reason
from .engine.frost import FROST_RAISE, FrostGuard
from .model import OFF_HVAC, RoomConfig
from .runtime import RoomRuntime


class FrostMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def lowest_temperature(self, room: RoomConfig) -> float | None:
        """The lowest reading of the room: one stuck sensor must not hide a cold room."""
        raw = []
        if room.temp_sensor_enabled and room.temp_sensor and (state := self.hass.states.get(room.temp_sensor)):
            raw.append(state.state)
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                raw.append(state.attributes.get("current_temperature"))
        values = []
        for item in raw:
            try:
                values.append(float(item))
            except (TypeError, ValueError):
                continue
        return min((v for v in values if isfinite(v)), default=None)

    @staticmethod
    def _wanted(room: RoomConfig, rt: RoomRuntime, decision: Decision) -> float | None:
        """The temperature the room is set to by this decision; None = switched off."""
        if decision.hold:
            return rt.last_sent
        if decision.target is None and room.off_mode != OFF_HVAC:
            return room.off_target
        return decision.target

    def _frost_window(self, room: RoomConfig, decision: Decision) -> bool:
        return decision.reason is Reason.WINDOW or self.device_window_open(room)

    def _protect_from_frost(self, room: RoomConfig, rt: RoomRuntime, now: datetime, decision: Decision) -> Decision:
        """Replace a decision that would leave a too cold room off or colder than the frost target."""
        cfg = self.data.settings.feature("frost")
        if not cfg["enabled"]:
            rt.frost, rt.frost_blind_since = FrostGuard(), None
            return decision
        minimum = float(cfg["min_temp"])
        low, high = self.target_range(room)
        target = min(max(round(minimum + FROST_RAISE, 1), low), high)
        reading = self.lowest_temperature(room)
        rt.frost_blind_since = (rt.frost_blind_since or now) if reading is None else None
        wanted = self._wanted(room, rt, decision)
        can_heat = (wanted is None or wanted < target) and not self._frost_window(room, decision)
        if not rt.frost.update(now, reading, minimum, can_heat=can_heat) or not can_heat:
            return decision
        if decision.hold:
            self.log("Manual override cleared: too low for frost protection", room.name)
            rt.override = None
        if decision.reason in (Reason.OUTSIDE_SEASON, Reason.AWAY):
            rt.take_control = True  # nobody wants heating now, so an off thermostat is not a choice to respect
        return Decision(target, Reason.FROST)

    def _frost_warnings(self, now: datetime, found: dict[str, tuple]) -> None:
        """Add the frost warnings; they do not depend on the switch of the general warnings."""
        settings = self.data.settings
        cfg = settings.feature("frost")
        if not cfg["enabled"]:
            return
        minimum = (float(cfg["min_temp"]), "g")
        for room in self.rooms.values():
            rt = self.runtime[room.id]
            if rt.frost_blind_since is not None:
                minutes = int((now - rt.frost_blind_since).total_seconds() // 60)
                if minutes >= int(settings.feature("warnings")["unavailable_minutes"]):
                    found[f"{room.id}:frost_blind"] = ("warning_frost_blind", {"room": room.name, "minutes": minutes}, {})
            if rt.decision is None or not rt.frost.report(now):
                continue
            key = f"{room.id}:frost"
            if not rt.frost.active:
                found[key] = (
                    "warning_frost_past", {"room": room.name, "time": f"{rt.frost.last_cold:%H:%M}"}, {"minimum": minimum}
                )
                continue
            message, numbers = self._frost_status(room, rt)
            found[key] = (message, {"room": room.name}, {"current": (rt.frost.reading, "g"), "minimum": minimum, **numbers})

    def _frost_status(self, room: RoomConfig, rt: RoomRuntime) -> tuple[str, dict]:
        """What is done about a too cold room: message key and its extra numbers."""
        states = {e: self.hass.states.get(e) for e in room.climates}
        usable = {e: s for e, s in states.items() if s is not None and s.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)}
        if not usable:
            return "warning_frost_unavailable", {}
        wanted = self._wanted(room, rt, rt.decision)
        lowered = wanted is None or wanted < rt.frost.reading
        if self.device_window_open(room) or (rt.decision.reason is Reason.WINDOW and lowered):
            return "warning_frost_window", {}
        if wanted is None or all(
            s.state == STATE_OFF and (rt.decision.hold or e in rt.off_noted) for e, s in usable.items()
        ):
            return "warning_frost_off", {}
        return "warning_frost", {"target": (wanted, "g")}
