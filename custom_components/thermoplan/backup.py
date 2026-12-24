"""Export and restore of the whole Thermoplan setup as JSON (no Home Assistant imports).

An export holds profiles, schedules, rooms with their plans and all settings including
presence rules. Learned data and heating statistics are only included on request (to move
to another Home Assistant); runtime state (holds, away) never is.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import date, datetime
from math import isfinite
from typing import Any

from .engine.learning import HEAT, IDLE, MAX_SAMPLES, Sample
from .engine.schedule import Schedule, validate
from .model import (
    MAX_STATS_DAYS,
    Settings,
    StoreData,
    check_settings,
    schedule_from_dict,
    schedule_to_dict,
    settings_from_dict,
    settings_to_dict,
)

FORMAT = "thermoplan"
VERSION = 1
MAX_DAY_MINUTES = 25 * 60  # the day the clocks go back has 25 hours


class BackupInvalid(ValueError):
    """The file is not a Thermoplan export or cannot be restored."""


def build_export(
    data: StoreData, rooms: list[dict[str, Any]], exported: str, include_history: bool = False
) -> dict[str, Any]:
    """``rooms``: ``{"id", "name", "data"}`` per room (``data`` = the subentry data).

    ``include_history`` adds ``samples`` (learned) and ``stats`` (heating minutes per day) to each
    room. Versions that do not know these keys ignore them, so the format version stays the same.
    """

    def history(room_id: str) -> dict[str, Any]:
        if not include_history:
            return {}
        return {
            "samples": list(data.learning.get(room_id, {}).get("samples", [])),
            "stats": dict(data.stats.get(room_id, {})),
        }

    return {
        "format": FORMAT,
        "version": VERSION,
        "exported": exported,
        "profiles": list(data.profiles),
        "active_profile": data.state.active_profile,
        "schedules": {name: schedule_to_dict(s) for name, s in data.schedules.items()},
        "settings": settings_to_dict(data.settings),
        "rooms": [
            {
                "id": room["id"],
                "name": room["name"],
                "data": dict(room["data"]),
                "plan": dict(data.room_plans.get(room["id"], {})),
                **history(room["id"]),
            }
            for room in rooms
        ],
    }


@dataclass
class RestoreRoom:
    """A room from the file; ``target_id`` is the existing room it replaces (None = create)."""

    name: str
    data: dict[str, Any]
    plan: dict[str, str]
    target_id: str | None = None
    samples: list[dict[str, Any]] = field(default_factory=list)  # learned data, if the file has it
    stats: dict[str, float] = field(default_factory=dict)  # heating minutes per day, if the file has them


def _read_samples(raw: Any) -> tuple[list[dict[str, Any]], int]:
    """The usable learned samples and how many entries were not; a broken one would stop the integration loading."""
    if raw is None:
        return [], 0
    if not isinstance(raw, list):
        return [], 1
    good = []
    for item in raw:
        try:
            sample = Sample.from_dict(item)
            datetime.fromisoformat(sample.at)
            numbers = [sample.minutes, sample.delta, sample.t_avg, sample.rate, sample.t_out or 0.0]
            if sample.kind in (HEAT, IDLE) and all(isfinite(n) for n in numbers):
                good.append(sample.to_dict())
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            continue
    return good, len(raw) - len(good)


def _read_stats(raw: Any) -> tuple[dict[str, float], int]:
    """The usable heating days and how many entries were not."""
    if raw is None:
        return {}, 0
    if not isinstance(raw, dict):
        return {}, 1
    good = {}
    for day, value in raw.items():
        try:
            minutes = float(value)
            if date.fromisoformat(day).isoformat() == day and 0 <= minutes <= MAX_DAY_MINUTES:
                good[day] = minutes
        except (OverflowError, TypeError, ValueError):
            continue
    return good, len(raw) - len(good)


def merge_history(data: StoreData, room_id: str, room: RestoreRoom) -> None:
    """Add the learned data and heating statistics of a restored room; nothing recorded here is lost."""
    if room.samples:
        mine = data.learning.get(room_id, {}).get("samples", [])
        by_end = {(s["at"], s["kind"]): s for s in [*room.samples, *mine]}
        newest = sorted(by_end.values(), key=lambda s: datetime.fromisoformat(s["at"]).timestamp())
        data.learning[room_id] = {**data.learning.get(room_id, {}), "samples": newest[-MAX_SAMPLES:]}
    if room.stats:
        days = dict(data.stats.get(room_id, {}))
        for day, minutes in room.stats.items():
            # The day of the export is only partly recorded in the file, so the larger number is the full one.
            days[day] = max(minutes, days.get(day, 0.0))
        data.stats[room_id] = {day: days[day] for day in sorted(days)[-MAX_STATS_DAYS:]}


def forget_rooms(data: StoreData, rooms: Collection[str]) -> None:
    """Drop the learned data and heating statistics of every room that is not in ``rooms``."""
    for history in (data.learning, data.stats):
        for room_id in [i for i in history if i not in rooms]:
            del history[room_id]


@dataclass
class RestorePlan:
    profiles: list[str]
    active_profile: str | None
    schedules: dict[str, Schedule]
    settings: Settings
    rooms: list[RestoreRoom]
    remove: list[str] = field(default_factory=list)  # existing room ids to delete
    keep: dict[str, dict[str, str]] = field(default_factory=dict)  # existing rooms not in the file -> their cleaned plan
    warnings: list[str] = field(default_factory=list)

    def report(self, names: dict[str, str], dry_run: bool) -> dict[str, Any]:
        return {
            "dry_run": dry_run,
            "profiles": list(self.profiles),
            "schedules": list(self.schedules),
            "rooms_updated": [r.name for r in self.rooms if r.target_id],
            "rooms_created": [r.name for r in self.rooms if not r.target_id],
            "rooms_removed": [names.get(i, i) for i in self.remove],
            "rooms_kept": [names.get(i, i) for i in self.keep],
            "history": [
                {"room": r.name, "samples": len(r.samples), "days": len(r.stats)}
                for r in self.rooms
                if r.samples or r.stats
            ],
            "warnings": list(self.warnings),
        }


def plan_restore(
    payload: Any,
    existing: list[dict[str, Any]],
    current_plans: dict[str, dict[str, str]],
    remove_missing: bool = False,
    validate_room: Callable[[dict[str, Any]], dict[str, Any]] = dict,
) -> RestorePlan:
    """Check an export and work out what restoring it changes.

    ``existing``: the current rooms as ``{"id", "name", "data"}``. A room in the file replaces the
    room with the same id (same instance), else the one with the same main thermostat, else it is
    created. ``validate_room`` normalises room data and raises ``ValueError`` when it is invalid.
    """
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise BackupInvalid("This is not a Thermoplan export")
    version = payload.get("version")
    if not isinstance(version, int) or version > VERSION:
        raise BackupInvalid(f"Unsupported export version {version!r}; update Thermoplan first")

    warnings: list[str] = []

    profiles = payload.get("profiles")
    if not isinstance(profiles, list) or not all(isinstance(p, str) and p.strip() for p in profiles):
        raise BackupInvalid("Profiles must be a list of names")
    if len(set(profiles)) != len(profiles):
        raise BackupInvalid("Profile names must be unique")

    raw_schedules = payload.get("schedules") or {}
    if not isinstance(raw_schedules, dict):
        raise BackupInvalid("Schedules must be an object")
    schedules: dict[str, Schedule] = {}
    for name, raw in raw_schedules.items():
        try:
            schedule = schedule_from_dict({**raw, "name": name})
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            raise BackupInvalid(f"Schedule '{name}' is malformed: {err}") from err
        if errors := validate(schedule):
            raise BackupInvalid(f"Schedule '{name}': " + "; ".join(errors))
        schedules[name] = schedule

    try:
        settings = settings_from_dict(payload.get("settings") or {})
        check_settings(settings)
    except (KeyError, TypeError, ValueError, AttributeError) as err:
        raise BackupInvalid(f"Settings are malformed: {err}") from err
    if settings.away_profile is not None and settings.away_profile not in profiles:
        warnings.append(f"Away profile '{settings.away_profile}' does not exist; rooms will be off while away")
        settings.away_profile = None
    rules = []
    for rule in settings.presence_rules:
        if rule.profile in profiles:
            rules.append(rule)
        else:
            warnings.append(f"Presence rule '{rule.state}' skipped: profile '{rule.profile}' does not exist")
    settings.presence_rules = rules

    active = payload.get("active_profile")
    if active not in profiles:
        active = profiles[0] if profiles else None

    def clean_plan(plan: dict[str, str], room: str) -> dict[str, str]:
        result = {}
        for profile, schedule in plan.items():
            if profile in profiles and schedule in schedules:
                result[profile] = schedule
            else:
                warnings.append(f"Room '{room}': plan entry '{profile}' -> '{schedule}' skipped (unknown profile or schedule)")
        return result

    by_id = {room["id"]: room for room in existing}
    by_entity = {room["data"].get("climate_entity"): room["id"] for room in existing}
    used: set[str] = set()
    rooms: list[RestoreRoom] = []
    raw_rooms = payload.get("rooms") or []
    if not isinstance(raw_rooms, list):
        raise BackupInvalid("Rooms must be a list")
    for index, raw in enumerate(raw_rooms):
        if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
            raise BackupInvalid(f"Room {index + 1} is malformed")
        name = str(raw.get("name") or "").strip() or f"Room {index + 1}"
        try:
            data = validate_room(dict(raw["data"]))
        except ValueError as err:
            raise BackupInvalid(f"Room '{name}': {err}") from err
        raw_id = raw.get("id") if isinstance(raw.get("id"), str) else None
        target = raw_id if raw_id in by_id else by_entity.get(data.get("climate_entity"))
        if target in used:
            warnings.append(f"Room '{name}' uses the same thermostat as another room in the file; created as a new room")
            target = None
        if target:
            used.add(target)
        plan = raw.get("plan") or {}
        if not isinstance(plan, dict):
            raise BackupInvalid(f"Room '{name}': plan is malformed")
        samples, bad_samples = _read_samples(raw.get("samples"))
        stats, bad_days = _read_stats(raw.get("stats"))
        if bad_samples:
            warnings.append(f"Room '{name}': {bad_samples} invalid learned data entries skipped")
        if bad_days:
            warnings.append(f"Room '{name}': {bad_days} invalid heating statistics entries skipped")
        rooms.append(
            RestoreRoom(
                name=name, data=data, plan=clean_plan(plan, name), target_id=target, samples=samples, stats=stats
            )
        )

    remove: list[str] = []
    keep: dict[str, dict[str, str]] = {}
    for room in existing:
        if room["id"] in used:
            continue
        if remove_missing:
            remove.append(room["id"])
        else:
            plan = current_plans.get(room["id"], {})
            keep[room["id"]] = {p: s for p, s in plan.items() if p in profiles and s in schedules}

    return RestorePlan(
        profiles=list(profiles),
        active_profile=active,
        schedules=schedules,
        settings=settings,
        rooms=rooms,
        remove=remove,
        keep=keep,
        warnings=warnings,
    )
