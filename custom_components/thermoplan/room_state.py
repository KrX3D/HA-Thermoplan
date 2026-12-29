"""The part of a room's runtime state that survives restarts and reloads.

Kept in its own small store (``thermoplan.rooms``), not in the main one: it changes often, and a restore
reloads the integration several times while the main store holds data of rooms that are not loaded yet.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .engine.override import Override
from .model import CutoffSettings, RoomConfig
from .runtime import RoomRuntime


def dump_room(rt: RoomRuntime) -> dict[str, Any]:
    """What to store for a room; empty when there is nothing worth keeping."""
    out: dict[str, Any] = {}
    if rt.override is not None:
        out["override"] = {
            "started": rt.override.started.isoformat(), "minutes": rt.override.minutes,
            "entity": rt.override.entity, "last_sent": rt.last_sent, "sent_off": rt.sent_off,
        }
    if rt.window_since is not None:
        out["window"] = {
            "since": rt.window_since.isoformat(), "notified": rt.window_notified, "sensors": list(rt.window_open),
        }
    since = rt.cutoff.since
    if since is not None or not rt.cutoff.heating_allowed:
        out["cutoff"] = {
            "heating_allowed": rt.cutoff.heating_allowed, "since": None if since is None else since.isoformat(),
        }
    return out


def _past(raw: str, now: datetime) -> datetime:
    """A stored local time, never in the future (the clock may have been set back)."""
    return min(datetime.fromisoformat(raw), now)


def _restore_override(raw: dict[str, Any], room: RoomConfig, rt: RoomRuntime, now: datetime) -> None:
    entity = raw.get("entity")
    if room.override_minutes <= 0 or (entity is not None and entity not in room.climates):
        return  # switched off meanwhile, or the room has another thermostat now
    last_sent = None if raw.get("last_sent") is None else float(raw["last_sent"])
    rt.override = Override(_past(raw["started"], now), int(raw["minutes"]), entity)
    rt.last_sent, rt.sent_off = last_sent, bool(raw.get("sent_off"))


def _restore_window(raw: dict[str, Any], room: RoomConfig, rt: RoomRuntime, now: datetime) -> None:
    sensors = [e for e in room.window_sensors if e in raw["sensors"]]
    if not room.window_enabled or not sensors:
        return
    rt.window_since = _past(raw["since"], now)
    rt.window_notified, rt.window_open = bool(raw.get("notified")), sensors


def _restore_cutoff(raw: dict[str, Any], settings: CutoffSettings, rt: RoomRuntime, now: datetime) -> None:
    if not settings.enabled or not (settings.outdoor_sensor or settings.weather_entity):
        return
    since = None if raw.get("since") is None else _past(raw["since"], now)
    rt.cutoff.heating_allowed, rt.cutoff.since = bool(raw["heating_allowed"]), since
    rt.cutoff_logged = rt.cutoff.heating_allowed
    rt.cutoff_restored = True


def restore_room(raw: Any, room: RoomConfig, cutoff: CutoffSettings, rt: RoomRuntime, now: datetime) -> list[str]:
    """Bring stored state back as far as it fits the current settings; returns the unreadable parts."""
    if not isinstance(raw, dict):
        return ["everything"]
    failed = []
    for part, restore in (
        ("override", lambda data: _restore_override(data, room, rt, now)),
        ("window", lambda data: _restore_window(data, room, rt, now)),
        ("cutoff", lambda data: _restore_cutoff(data, cutoff, rt, now)),
    ):
        if part not in raw:
            continue
        try:
            restore(raw[part])
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            failed.append(part)
    return failed
