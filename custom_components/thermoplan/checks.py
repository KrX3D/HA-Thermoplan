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
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN
from .engine import battery
from .engine.cause import Hint, bt_not_followed, unreached_cause, valve_opening
from .model import RoomConfig, entity_references
from .runtime import MISSING_PREFIX, STARTUP_GRACE

BATTERY_HOLD = timedelta(minutes=30)
LEFT_OFF_WARN = timedelta(minutes=30)  # too cold with a thermostat something else switched off: warning
BT_NO_EFFECT_WARN = timedelta(minutes=60)  # Better Thermostat not followed this long: warning
BT_NO_EFFECT_LEARN = timedelta(minutes=10)  # and this long: heat-ups are not learned


def _json_dict(value: object) -> dict:
    """An attribute that is a dict or a JSON string of one (Better Thermostat uses both)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


Numbers = dict[str, tuple[float, str]]


def render(templates: dict[str, str], key: str, placeholders: dict[str, object], numbers: Numbers, language: str) -> str:
    """Fill a message template; the key itself if the template is missing or broken.

    ``numbers`` maps placeholders to (value, format spec); German gets a decimal comma.
    """
    comma = language.split("-")[0].lower() == "de"
    values = dict(placeholders)
    for name, (value, spec) in numbers.items():
        text = format(value, spec)
        values[name] = text.replace(".", ",") if comma else text
    try:
        return templates[key].format(**values)
    except (KeyError, IndexError, ValueError):
        return key


class WarningsMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    async def async_messages(self, language: str) -> dict[str, str]:
        """Message templates (``exceptions`` in the translations) by key, in one language.

        Home Assistant fills keys missing in that language from English.
        """
        prefix, suffix = f"component.{DOMAIN}.exceptions.", ".message"
        strings = await async_get_translations(self.hass, language, "exceptions", [DOMAIN])
        return {
            key[len(prefix):-len(suffix)]: text
            for key, text in strings.items()
            if key.startswith(prefix) and key.endswith(suffix)
        }

    async def async_message_sets(self) -> tuple[str, dict[str, str], dict[str, str]]:
        """Home Assistant's language, its message templates and the English ones (for the log)."""
        language = self.hass.config.language or "en"
        local = await self.async_messages(language)
        return language, local, (local if language == "en" else await self.async_messages("en"))

    async def async_texts(self, key: str, placeholders: dict[str, object], numbers: Numbers) -> tuple[str, str]:
        """A message in Home Assistant's language (warnings, notifications) and in English (the log)."""
        language, local, english = await self.async_message_sets()
        return render(local, key, placeholders, numbers, language), render(english, key, placeholders, numbers, "en")

    def bt_trvs(self, room: RoomConfig) -> set[str]:
        """The real thermostats Better Thermostat controls for the room's thermostats.

        Newer Better Thermostat versions list them in `calibration_balance` (a JSON string) and
        `calibrator_health`.
        """
        found: set[str] = set()
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is None:
                continue
            for attr in ("calibration_balance", "calibrator_health"):
                found.update(_json_dict(state.attributes.get(attr)))
        return found

    def bt_drives_setpoint(self, room: RoomConfig) -> bool:
        """Better Thermostat sets the real thermostat's setpoint itself, so it differs from the room target.

        Newer Better Thermostat versions (`control_mode` optimal / PID) use the TRV setpoint as a valve
        actuator (e.g. 6.5 to close, 30.5 to open) and list the TRVs they control (see `bt_trvs`).
        """
        return room.real_entity is not None and room.real_entity in self.bt_trvs(room)

    def low_batteries(self, room: RoomConfig, percent: float, voltage: float) -> dict[str, str]:
        """Low batteries of the room's thermostats: reporting entity -> reading (e.g. "2.1 V").

        Looks at the room thermostats, the real thermostat (if switched on) and the TRVs Better
        Thermostat lists: their battery attributes, Better Thermostat's `batteries` attribute and the
        battery / voltage entities of their devices.
        """
        devices = list(room.climates)
        if room.real_enabled and room.real_entity:
            devices.append(room.real_entity)
        devices += sorted(self.bt_trvs(room))
        registry = er.async_get(self.hass)
        found: dict[str, str] = {}
        seen: set[str] = set()
        for entity in dict.fromkeys(devices):
            state = self.hass.states.get(entity)
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                if reading := battery.low_from_attributes(state.attributes, percent, voltage):
                    found.setdefault(entity, reading)
                for source, info in _json_dict(state.attributes.get("batteries")).items():
                    if isinstance(info, dict) and (reading := battery.low_percent(info.get("battery"), percent)):
                        found.setdefault(info.get("battery_id") or source, reading)
            entry = registry.async_get(entity)
            if entry is None or entry.device_id is None or entry.device_id in seen:
                continue
            seen.add(entry.device_id)
            for other in er.async_entries_for_device(registry, entry.device_id):
                if other.entity_id == entity or other.domain not in ("sensor", "binary_sensor"):
                    continue
                st = self.hass.states.get(other.entity_id)
                if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                    continue
                reading = battery.low_from_entity(
                    other.domain,
                    st.attributes.get("device_class") or other.device_class or other.original_device_class,
                    st.state, st.attributes.get("unit_of_measurement"), percent, voltage,
                )
                if reading:
                    found.setdefault(other.entity_id, reading)
        return found

    def _unreached_cause(self, room: RoomConfig, state: Any, target: float, current: float) -> list[Hint]:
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

    def real_setpoint_gap(self, room: RoomConfig, state: Any) -> float | None:
        """How far the real thermostat's setpoint is from the room thermostat's (``state``).

        None when there is nothing to compare: no real thermostat, either one off or without a setpoint,
        or Better Thermostat moves the real setpoint on purpose (valve control), so they never match.
        """
        if not room.real_enabled or not room.real_entity or state.state == STATE_OFF:
            return None
        real = self.hass.states.get(room.real_entity)
        if real is None or real.state == STATE_OFF or self.bt_drives_setpoint(room):
            return None
        try:
            return abs(float(real.attributes["temperature"]) - float(state.attributes["temperature"]))
        except (KeyError, TypeError, ValueError):
            return None

    def _check_bt_effect(self, now: datetime) -> None:
        """Track per room since when Better Thermostat asks for heat the real thermostat does not give.

        Needs the real thermostat (room feature). Skipped while starting, with a window open and while the
        room thermostat or the real one is off or unavailable.
        """
        starting = self._started_at is None or now - self._started_at < STARTUP_GRACE
        for room in self.rooms.values():
            rt = self.runtime[room.id]
            found = None if starting else self._bt_not_followed(room, rt)
            if found is None:
                rt.bt_no_effect_since, rt.bt_no_effect = None, None
            else:
                rt.bt_no_effect_since, rt.bt_no_effect = rt.bt_no_effect_since or now, found

    def _bt_not_followed(self, room: RoomConfig, rt: Any) -> tuple[float, dict] | None:
        """(valve % asked for, real thermostat attributes) when Better Thermostat's demand does not reach it."""
        if not (room.real_enabled and room.real_entity):
            return None
        real = self.hass.states.get(room.real_entity)
        if real is None or real.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, STATE_OFF):
            return None
        if rt.window_since is not None or self.device_window_open(room):
            return None
        current = self.room_temperature(room)
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, STATE_OFF):
                continue
            demand = bt_not_followed(state.attributes, room.real_entity, real.attributes, current)
            if demand is not None:
                return demand, dict(real.attributes)
        return None

    def bt_ignored(self, rt: Any, now: datetime) -> bool:
        """Better Thermostat's heat has not reached the real thermostat for a while: do not learn from it."""
        return rt.bt_no_effect_since is not None and now - rt.bt_no_effect_since >= BT_NO_EFFECT_LEARN

    def _bt_device_problem(self, room: RoomConfig, real: dict, cfg: dict) -> bool:
        """Better Thermostat reports the real thermostat as not healthy, or its battery is low."""
        for entity in room.climates:
            state = self.hass.states.get(entity)
            health = _json_dict(state.attributes.get("calibrator_health")) if state is not None else {}
            if room.real_entity in health and str(health[room.real_entity]).lower() != "healthy":
                return True
        return battery.low_from_attributes(real, float(cfg["battery_percent"]), float(cfg["battery_voltage"])) is not None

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
        """Raise and clear warnings: thermostat unavailable, room not reaching its target, real device not following, low battery."""
        cfg = self.data.settings.feature("warnings")
        frost = self.data.settings.feature("frost")
        if not cfg["enabled"] and not frost["enabled"]:
            self.warnings, self.warnings_logged = {}, {}
            return
        # templates are loaded first: from here to the swap below nothing awaits, so evaluations
        # running at the same time cannot raise (and notify) the same warning twice
        language, local, english = await self.async_message_sets()
        # warning id -> message key, placeholders, numbers and optional hints (message key, numbers) joined into {cause}
        found: dict[str, tuple] = {}
        self._frost_warnings(now, found)
        for room in self.rooms.values() if cfg["enabled"] else ():
            rt = self.runtime[room.id]
            # low batteries; held for BATTERY_HOLD so a short dip (e.g. while the motor runs) is not reported
            low = (
                self.low_batteries(room, float(cfg["battery_percent"]), float(cfg["battery_voltage"]))
                if cfg["battery"] else {}
            )
            if low:
                rt.battery_since = rt.battery_since or now
                if now - rt.battery_since >= BATTERY_HOLD:
                    items = ", ".join(f"{entity} ({reading})" for entity, reading in low.items())
                    found[f"{room.id}:battery"] = ("warning_battery", {"room": room.name, "items": items}, {})
            else:
                rt.battery_since = None
            if rt.real_unavail_since is not None:
                minutes = int((now - rt.real_unavail_since).total_seconds() // 60)
                if minutes >= int(cfg["unavailable_minutes"]):
                    found[f"{room.id}:real_unavailable"] = (
                        "warning_real_unavailable", {"room": room.name, "entity": room.real_entity, "minutes": minutes}, {}
                    )
            if room.fan and rt.fan_unavail_since is not None:
                minutes = int((now - rt.fan_unavail_since).total_seconds() // 60)
                if minutes >= int(cfg["unavailable_minutes"]):
                    found[f"{room.id}:fan_unavailable"] = (
                        "warning_fan_unavailable", {"room": room.name, "entity": room.fan, "minutes": minutes}, {}
                    )
            states = [self.hass.states.get(e) for e in room.climates]
            state = next((s for s in states if s is not None and s.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)), None)
            # unavailable (every thermostat of the room)
            if state is None:
                rt.unavail_since = rt.unavail_since or now
                rt.left_off_since = None
                minutes = int((now - rt.unavail_since).total_seconds() // 60)
                if minutes >= int(cfg["unavailable_minutes"]):
                    found[f"{room.id}:unavailable"] = ("warning_unavailable", {"room": room.name, "minutes": minutes}, {})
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
                    hints = self._unreached_cause(room, state, target, current)
                    found[f"{room.id}:unreachable"] = (
                        "warning_unreachable_cause" if hints else "warning_unreachable", {"room": room.name},
                        {"current": (current, "g"), "target": (target, "g"), "hours": (hours, ".1f")}, hints,
                    )
            else:
                rt.unreach_since = None
            # off, but not by Thermoplan, although the room needs heat (frost protection has its own warning)
            off = self.left_off(room, rt)
            if off and current is not None and current < target - 0.5 and not rt.frost.active:
                rt.left_off_since = rt.left_off_since or now
                minutes = int((now - rt.left_off_since).total_seconds() // 60)
                if now - rt.left_off_since >= LEFT_OFF_WARN:
                    found[f"{room.id}:left_off"] = (
                        "warning_left_off", {"room": room.name, "entity": ", ".join(off), "minutes": minutes},
                        {"current": (current, "g"), "target": (target, "g")},
                    )
            else:
                rt.left_off_since = None
            # the real device does not follow Better Thermostat
            gap = self.real_setpoint_gap(room, state)
            if gap is not None and gap >= float(cfg["mismatch"]) and not window:
                rt.mismatch_since = rt.mismatch_since or now
                if (now - rt.mismatch_since) >= timedelta(minutes=30):
                    found[f"{room.id}:mismatch"] = ("warning_mismatch", {"room": room.name}, {"gap": (gap, "g")})
            else:
                rt.mismatch_since = None
            # Better Thermostat asks for heat, but the real thermostat does not follow
            if rt.bt_no_effect is not None and now - rt.bt_no_effect_since >= BT_NO_EFFECT_WARN:
                demand, real = rt.bt_no_effect
                hints: list[Hint] = []
                valve = valve_opening(real)
                if valve is not None:
                    hints.append(("cause_valve", {"valve": (valve * 100, ".0f")}))
                try:
                    hints.append(("cause_trv_setpoint", {
                        "setpoint": (float(real["temperature"]), "g"), "reading": (float(real["current_temperature"]), "g"),
                    }))
                except (KeyError, TypeError, ValueError):
                    pass
                minutes = int((now - rt.bt_no_effect_since).total_seconds() // 60)
                message = "warning_bt_no_effect_device" if self._bt_device_problem(room, real, cfg) else "warning_bt_no_effect"
                found[f"{room.id}:bt_no_effect"] = (
                    message, {"room": room.name, "entity": room.real_entity, "minutes": minutes},
                    {"demand": (demand, ".0f")}, hints or [("cause_trv_silent", {})],
                )
        # warnings and notifications in Home Assistant's language, the log in English like all its events
        active: dict[str, str] = {}
        logged: dict[str, str] = {}
        for key, (message, placeholders, numbers, *rest) in found.items():
            hints = rest[0] if rest else []
            for out, templates, lang in ((active, local, language), (logged, english, "en")):
                cause = "; ".join(render(templates, hint, {}, values, lang) for hint, values in hints)
                out[key] = render(templates, message, {**placeholders, "cause": cause}, numbers, lang)
        # swap before awaiting the notifications: an evaluation running meanwhile must see the new
        # set, or it raises (and notifies) the same warning a second time
        previous, self.warnings = self.warnings, active
        previous_logged, self.warnings_logged = self.warnings_logged, logged
        for key in previous:
            if key not in active:
                self.log(f"Resolved: {previous_logged.get(key, previous[key])}", kind="warning")
        raised = [key for key in active if key not in previous]
        for key in raised:
            self.log(f"Warning: {logged[key]}", level=logging.WARNING, kind="warning")
        for key in raised:
            if (frost if ":frost" in key else cfg)["notify"]:
                await self.async_notify("Thermoplan", active[key])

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
