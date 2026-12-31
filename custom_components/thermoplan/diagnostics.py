"""Download diagnostics: configuration, current state, learned models and the end of the log."""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import datetime
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .controller import Controller, local_now
from .model import entity_references, settings_to_dict, schedule_to_dict

LOG_EVENTS = 300  # newest events in the file
STATS_DAYS = 14  # newest heating statistics days per room

# These files usually end up in public issues: hide who lives here, where they go and what is in
# their calendar. Presence states "home"/"not_home" are not personal and stay readable.
SETTINGS_REDACT = {"person_entities", "person_entity", "match"}  # match = calendar event text (free day, calendar away)
GLOBAL_REDACT = {"free_reason", "event"}  # free day reason and calendar away event title
PERSON_ATTR_REDACT = {
    "friendly_name", "latitude", "longitude", "gps_accuracy", "altitude", "user_id", "id",
    "device_trackers", "source", "entity_picture", "in_zones",
}
CALENDAR_ATTR_REDACT = {"message", "description", "location"}
PLAIN_STATES = {None, "home", "not_home"}
# Quoted person states / zone names and calendar titles in our own log messages.
_LOG_PATTERNS = (
    # Anchored on the person so "Profile changed from 'A' to 'B'" keeps its profile names; the presence
    # source also ends a "Profile changed ... (presence rule: ...)" line, hence ")" and " (kept".
    (re.compile(r"(person\.\S+ changed from )'.*?' to '.*?'(?=;|\)|$| \(kept)"),
     rf"\1'{REDACTED}' to '{REDACTED}'"),
    # Several persons: the common state follows the person's own change.
    (re.compile(r"(household changed from )'.*?' to '.*?'(?=;|\)|$| \(kept)"),
     rf"\1'{REDACTED}' to '{REDACTED}'"),
    (re.compile(r"(Presence rule from ).*? to '.*?'(?= removed: its profile )"),
     rf"\1'{REDACTED}' to '{REDACTED}'"),
    (re.compile(r"calendar event '.*?'(?=;|$)"), f"calendar event '{REDACTED}'"),
    (re.compile(r"Away from calendar started \('.*?'(?=, until|\))"), f"Away from calendar started ('{REDACTED}'"),
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value is not None else None


def _room(controller: Controller, room_id: str, now: datetime) -> dict[str, Any]:
    room = controller.rooms[room_id]
    rt = controller.runtime.get(room_id)
    model = controller.models.get(room_id)
    min_samples = int(controller.data.settings.feature("learning")["min_samples"])
    learning = controller.data.learning.get(room_id, {})
    stats = controller.data.stats.get(room_id, {})
    out: dict[str, Any] = {
        "id": room.id,
        "name": room.name,
        "config": dict(controller.entry.subentries[room_id].data) if room_id in controller.entry.subentries else None,
        "plan": controller.data.room_plans.get(room_id, {}),
        "room_temperature": controller.room_temperature(room),
        "device_window_open": controller.device_window_open(room),
        "model": None if model is None else {**asdict(model), "ready": model.ready(min_samples)},
        "learning_samples": learning.get("samples", []),
        "preheat_results": learning.get("heatups", []),
        "learning_sample_count": len(learning.get("samples", [])),
        "stats": {day: stats[day] for day in sorted(stats)[-STATS_DAYS:]},
        "warnings": {k: v for k, v in controller.warnings.items() if k.startswith(f"{room_id}:")},
    }
    if rt is not None:
        decision = rt.decision
        out["runtime"] = {
            "decision": None if decision is None else {
                "target": decision.target, "reason": str(decision.reason), "hold": decision.hold,
            },
            "target": rt.target,
            "base_target": rt.base_target,
            "prev_target": rt.prev_target,
            "adjustments": rt.adjustments,
            "last_sent": rt.last_sent,
            "sent_off": rt.sent_off,
            "last_command": _iso(rt.last_command),
            "take_control": rt.take_control,
            "override": None if rt.override is None else {
                "started": _iso(rt.override.started),
                "minutes": rt.override.minutes,
                "active": rt.override.active(now),
            },
            "cutoff": {
                "heating_allowed": rt.cutoff.heating_allowed,
                "offset": rt.cutoff.offset,
                "threshold": rt.cutoff.threshold,
                "since": _iso(rt.cutoff.since),
            },
            "learning": rt.learning,
            "learn_note": rt.learn_note,
            "learn_state": rt.learn_state,
            "window_since": _iso(rt.window_since),
            "window_notified": rt.window_notified,
            "device_window": rt.device_window,
            "occupancy_raw": rt.occ_raw,
            "occupancy_raw_since": _iso(rt.occ_raw_since),
            "occupancy_settled": rt.occ_settled,
            "unavailable_since": _iso(rt.unavail_since),
            "unreached_since": _iso(rt.unreach_since),
            "left_off_since": _iso(rt.left_off_since),
            "mismatch_since": _iso(rt.mismatch_since),
            "bt_no_effect_since": _iso(rt.bt_no_effect_since),
            "heating": rt.stat_heating,
            "frost": {
                "active": rt.frost.active,
                "reading": rt.frost.reading,
                "below_since": _iso(rt.frost.below_since),
                "heating_since": _iso(rt.frost.heating_since),
                "last_cold": _iso(rt.frost.last_cold),
                "no_reading_since": _iso(rt.frost_blind_since),
            },
            "fan": None if room.fan is None else {
                "entity": room.fan,
                "state": rt.fan_state,
                "reason": rt.fan_reason,
                "on_by_us": room.fan in controller.data.state.fan_on_by_us,
                "manual_until": _iso(rt.fan_manual_until),
                "heating_last": _iso(rt.fan_heat_last),
                "unavailable_since": _iso(rt.fan_unavail_since),
            },
        }
    return out


def _state(controller: Controller) -> dict[str, Any]:
    out = vars(controller.data.state).copy()
    presence = out["presence"]
    if isinstance(presence, dict) and presence:
        pending = presence.get("pending")
        out["presence"] = {
            "state": _plain_state(presence.get("state")),
            "pending": {"from": _plain_state(pending.get("from")), "since": pending.get("since")}
            if isinstance(pending, dict) else None,
        }
    return out


def _plain_state(state: Any) -> Any:
    """``home`` and ``not_home`` stay readable, zone names do not."""
    return state if state in PLAIN_STATES else REDACTED


def _settings(controller: Controller) -> dict[str, Any]:
    out = async_redact_data(settings_to_dict(controller.data.settings), SETTINGS_REDACT)
    for rule in out["presence_rules"]:  # zone names
        for key in ("state", "from_state"):
            if key in rule:
                rule[key] = _plain_state(rule[key])
    return out


def _entity_states(hass: HomeAssistant, controller: Controller) -> dict[str, Any]:
    """State and attributes of every entity the configuration uses."""
    out: dict[str, Any] = {}
    for ref in entity_references(controller.data.settings, list(controller.rooms.values())):
        state = hass.states.get(ref.entity)
        value = None if state is None else state.state
        attributes = None if state is None else dict(state.attributes)
        if ref.entity.startswith("person."):  # also a room's occupancy entity
            if value not in PLAIN_STATES:
                value = REDACTED  # a zone name
            attributes = async_redact_data(attributes, PERSON_ATTR_REDACT)
        elif ref.entity.startswith("calendar."):
            attributes = async_redact_data(attributes, CALENDAR_ATTR_REDACT)
        out[ref.entity] = {
            "kind": ref.kind,
            "room": ref.room_name,
            "state": value,
            "attributes": attributes,
            "last_changed": None if state is None else _iso(state.last_changed),
        }
    return out


def _redact_text(text: str) -> str:
    for pattern, replacement in _LOG_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _numbered(entities: list[str], domain: str) -> dict[str, str]:
    """Stand-ins for the ids; numbered when there are several, so a report still tells them apart."""
    return {
        entity: f"{domain}.{REDACTED}" if len(entities) == 1 else f"{domain}.{REDACTED}_{n}"
        for n, entity in enumerate(entities, 1)
    }


def _private_ids(hass: HomeAssistant, controller: Controller) -> dict[str, str]:
    """Ids that name somebody: persons, calendars (often an e-mail address) and the notify service (a phone)."""
    settings = controller.data.settings
    calendars: list[str] = []
    for name in ("free_calendar", "calendar_away"):
        entity = settings.feature(name).get("entity")
        if entity and entity not in calendars:
            calendars.append(entity)
    # Every person, not only the configured ones: a group used for occupancy lists its members.
    used = [*settings.person_entities, *(room.occupancy_entity for room in controller.rooms.values())]
    persons = [e for e in [*used, *hass.states.async_entity_ids("person")] if e and e.startswith("person.")]
    out = {**_numbered(calendars, "calendar"), **_numbered(list(dict.fromkeys(persons)), "person")}
    if settings.notify_service:
        out[settings.notify_service] = f"notify.{REDACTED}"
    return out


def _replace_ids(value: Any, ids: dict[str, str]) -> Any:
    """Replace the ids everywhere: values, dict keys and log text."""
    if isinstance(value, str):
        for old in sorted(ids, key=len, reverse=True):  # calendar.a_b before calendar.a
            value = value.replace(old, ids[old])
        return value
    if isinstance(value, dict):
        return {_replace_ids(k, ids): _replace_ids(v, ids) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_replace_ids(v, ids) for v in value]
    return value


def _log(controller: Controller) -> list[dict[str, Any]]:
    out = []
    for event in list(controller.events)[-LOG_EVENTS:]:
        event = dict(event)
        for key in ("message", "detail"):
            if isinstance(event.get(key), str):
                event[key] = _redact_text(event[key])
        out.append(event)
    return out


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """One JSON file with everything needed to follow a report from a real house."""
    controller: Controller = entry.runtime_data
    integration = await async_get_integration(hass, DOMAIN)
    now = local_now()
    data = controller.data
    global_state = async_redact_data({
        "active_profile": data.state.active_profile,
        "season_active": controller.season_active,
        "away": controller.away_active,
        "away_info": controller.away_info,
        "away_days": controller.away_days,
        "free_day": controller.free_day,
        "free_reason": controller.free_reason,
        "calendar_away": controller.calendar_away,
        "forecast_warm": controller.forecast_warm,
        "forecast_max": controller.forecast_max,
        "holds": [h.to_dict() for h in controller.holds],
        "warnings": controller.warnings,
    }, GLOBAL_REDACT)
    return _replace_ids({
        "version": str(integration.version),
        "now": _iso(now),
        "global": global_state,
        "profiles": data.profiles,
        "settings": _settings(controller),
        "schedules": {name: schedule_to_dict(s) for name, s in data.schedules.items()},
        "state": _state(controller),
        "rooms": [_room(controller, room_id, now) for room_id in controller.rooms],
        "entities": _entity_states(hass, controller),
        "log": _log(controller),
    }, _private_ids(hass, controller))
