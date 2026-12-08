"""Warnings, Repairs issues for missing entities and notifications."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .engine.cause import unreached_cause
from .model import RoomConfig, entity_references
from .runtime import MISSING_PREFIX, STARTUP_GRACE


class WarningsMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def bt_drives_setpoint(self, room: RoomConfig) -> bool:
        """Better Thermostat sets the real thermostat's setpoint itself, so it differs from the room target.

        Newer Better Thermostat versions (`control_mode` optimal / PID) use the TRV setpoint as a valve
        actuator (e.g. 6.5 to close, 30.5 to open) and list the TRVs they control in `calibration_balance`
        (a JSON string) and `calibrator_health`.
        """
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is None:
                continue
            for attr in ("calibration_balance", "calibrator_health"):
                value = state.attributes.get(attr)
                if isinstance(value, str):
                    try:
                        value = json.loads(value)
                    except ValueError:
                        continue
                if isinstance(value, dict) and room.real_entity in value:
                    return True
        return False

    def _unreached_cause(self, room: RoomConfig, state: Any, target: float, current: float) -> list[str]:
        """Hints for the not-reached warning from the real thermostat's valve, setpoint and reading."""
        real = None
        if room.real_enabled and room.real_entity:
            real_state = self.hass.states.get(room.real_entity)
            if real_state is not None and real_state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                real = real_state.attributes
        try:
            room_target = float(state.attributes["temperature"])
        except (KeyError, TypeError, ValueError):
            room_target = target
        return unreached_cause(
            room_target, current, real=real,
            bt_valve_control=real is not None and self.bt_drives_setpoint(room),
            room_action=state.attributes.get("hvac_action"),
        )

    def _check_real(self, now: datetime) -> None:
        """Log when a room's real thermostat becomes unavailable and when it is back.

        It is read only, so nothing breaks: heating detection falls back to the room thermostat.
        """
        for room in self.rooms.values():
            rt = self.runtime[room.id]
            if not (room.real_enabled and room.real_entity):
                rt.real_unavail_since = None
                continue
            state = self.hass.states.get(room.real_entity)
            down = state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            if down and rt.real_unavail_since is None:
                rt.real_unavail_since = now
                starting = self._started_at is not None and now - self._started_at < STARTUP_GRACE
                self.log(
                    f"Real thermostat {room.real_entity} is unavailable; heating is detected from the room thermostat"
                    + (" (still starting up)" if starting else ""),
                    room.name, logging.INFO if starting else logging.WARNING,
                )
            elif not down and rt.real_unavail_since is not None:
                rt.real_unavail_since = None
                self.log(f"Real thermostat {room.real_entity} is available again", room.name)

    async def _check_warnings(self, now: datetime) -> None:
        """Raise and clear warnings: thermostat unavailable, room not reaching its target, real device not following."""
        cfg = self.data.settings.feature("warnings")
        if not cfg["enabled"]:
            self.warnings = {}
            return
        active: dict[str, str] = {}
        for room in self.rooms.values():
            rt = self.runtime[room.id]
            if rt.real_unavail_since is not None:
                minutes = int((now - rt.real_unavail_since).total_seconds() // 60)
                if minutes >= int(cfg["unavailable_minutes"]):
                    active[f"{room.id}:real_unavailable"] = (
                        f"{room.name}: the real thermostat {room.real_entity} has been unavailable for {minutes} min"
                    )
            states = [self.hass.states.get(e) for e in room.climates]
            state = next((s for s in states if s is not None and s.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)), None)
            # unavailable (every thermostat of the room)
            if state is None:
                rt.unavail_since = rt.unavail_since or now
                minutes = int((now - rt.unavail_since).total_seconds() // 60)
                if minutes >= int(cfg["unavailable_minutes"]):
                    active[f"{room.id}:unavailable"] = f"{room.name}: the thermostat has been unavailable for {minutes} min"
                continue
            rt.unavail_since = None
            window = rt.window_since is not None or self.device_window_open(room)
            if window != rt.device_window and rt.window_since is None:
                self.log("Window open (reported by the thermostat); warnings and learning paused" if window
                         else "Window closed (reported by the thermostat)", room.name)
            rt.device_window = window
            # not reaching the target; preheating raises the target before its block starts,
            # so the clock only starts with the block itself
            current = self.room_temperature(room)
            target = rt.decision.target if rt.decision is not None and not rt.decision.hold else None
            if (
                current is not None and target is not None and state.state != STATE_OFF
                and not window and rt.learning != "preheat" and current < target - 1.0
            ):
                rt.unreach_since = rt.unreach_since or now
                hours = (now - rt.unreach_since).total_seconds() / 3600
                if hours >= float(cfg["unreachable_hours"]):
                    text = f"{room.name}: {current:g} °C, the target of {target:g} °C has not been reached for {hours:.1f} h"
                    hints = self._unreached_cause(room, state, target, current)
                    if hints:
                        text += ". Likely cause: " + "; ".join(hints)
                    active[f"{room.id}:unreachable"] = text
            else:
                rt.unreach_since = None
            # the real device does not follow Better Thermostat; skipped when Better Thermostat
            # moves the real setpoint on purpose (valve control), as the setpoints then never match
            if room.real_enabled and room.real_entity and not self.bt_drives_setpoint(room):
                real = self.hass.states.get(room.real_entity)
                try:
                    gap = abs(float(real.attributes["temperature"]) - float(state.attributes["temperature"])) if real is not None else None
                except (KeyError, TypeError, ValueError):
                    gap = None
                real_off = real is not None and real.state == STATE_OFF
                if gap is not None and gap >= float(cfg["mismatch"]) and state.state != STATE_OFF and not window and not real_off:
                    rt.mismatch_since = rt.mismatch_since or now
                    if (now - rt.mismatch_since) >= timedelta(minutes=30):
                        active[f"{room.id}:mismatch"] = f"{room.name}: the real thermostat differs by {gap:g} °C from the room thermostat"
                else:
                    rt.mismatch_since = None
            else:
                rt.mismatch_since = None
        # swap before awaiting the notifications: an evaluation running meanwhile must see the new
        # set, or it raises (and notifies) the same warning a second time
        previous, self.warnings = self.warnings, active
        for key, text in previous.items():
            if key not in active:
                self.log(f"Resolved: {text}", kind="warning")
        raised = [text for key, text in active.items() if key not in previous]
        for text in raised:
            self.log(f"Warning: {text}", level=logging.WARNING, kind="warning")
        if cfg["notify"]:
            for text in raised:
                await self.async_notify("Thermoplan", text)

    def _check_missing(self, now: datetime) -> None:
        """A Repairs issue for every configured entity that no longer exists (renamed or deleted).

        Missing means: not in the entity registry and no state. Checked only once HA runs and the
        startup grace has passed, so integrations that load late are not reported.
        """
        if not self.hass.is_running or self._started_at is None or now - self._started_at < STARTUP_GRACE:
            return
        registry = er.async_get(self.hass)
        wanted: dict[str, object] = {}
        for ref in entity_references(self.data.settings, list(self.rooms.values())):
            if registry.async_get(ref.entity) is not None or self.hass.states.get(ref.entity) is not None:
                continue
            wanted[f"{MISSING_PREFIX}{ref.room_id or 'global'}_{ref.kind}_{ref.entity}"] = ref
        issues = ir.async_get(self.hass).issues
        existing = {iid for (domain, iid) in issues if domain == DOMAIN and iid.startswith(MISSING_PREFIX)}
        for issue_id in existing - wanted.keys():
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            self.log(f"Configured entity exists again or is no longer used ({issue_id[len(MISSING_PREFIX):]})", kind="warning")
        for issue_id, ref in wanted.items():
            if issue_id in existing:
                continue
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR if ref.kind == "thermostat" else ir.IssueSeverity.WARNING,
                translation_key=f"missing_{ref.kind}",
                translation_placeholders={"entity": ref.entity, "room": ref.room_name or ""},
            )
            self.log(f"Configured entity {ref.entity} ({ref.kind}) does not exist", ref.room_name,
                     level=logging.WARNING, kind="warning")

    async def async_notify(self, title: str, message: str) -> None:
        """Send a notification when notifications are switched on in the settings."""
        settings = self.data.settings
        if not settings.notify_enabled:
            return
        service = settings.notify_service or "persistent_notification.create"
        domain, _, name = service.partition(".")
        try:
            await self.hass.services.async_call(
                domain, name or "create", {"title": title, "message": message}, blocking=True
            )
        except HomeAssistantError as err:
            self.log(f"Notification via {service} failed: {err}", level=logging.WARNING)
