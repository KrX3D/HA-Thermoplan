"""Plain data model persisted by Thermoplan (no Home Assistant imports)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from datetime import time
from math import isfinite
from typing import Any

from .engine.schedule import Block, Schedule
from .engine.season import valid_month_day


@dataclass
class PresenceRule:
    """Switch to ``profile`` when the household changes to ``state`` (home, not_home or a zone name)."""

    state: str
    profile: str
    from_state: str | None = None  # only when coming from this state (e.g. "work" for pre-warming)
    delay: int | None = None  # minutes to wait first; None = the general leave delay


@dataclass
class CutoffSettings:
    """Outdoor cutoff; used globally or as a per-room override."""

    enabled: bool = False
    outdoor_sensor: str | None = None
    weather_entity: str | None = None
    off_after_minutes: int = 30
    on_after_minutes: int = 10
    offset: float = 0.0
    threshold: float | None = None  # fixed outdoor temperature; None = use the room target


FROST_RANGE = (5.0, 15.0)  # °C allowed as the frost protection minimum

# Optional global features. Each has its own "enabled" switch; the configured entity stays when it is off.
FEATURE_DEFAULTS: dict[str, dict[str, Any]] = {
    "presence_delay": {"enabled": False, "minutes": 10},
    "workday": {"enabled": False, "entity": None},
    "holiday": {"enabled": False, "entity": None},
    "free_calendar": {"enabled": False, "entity": None, "match": "Frei"},
    "free_day": {"weekday": 6},  # free days use the blocks of this weekday (0 = Monday ... 6 = Sunday)
    "calendar_away": {"enabled": False, "entity": None, "match": "Urlaub"},
    "forecast": {"enabled": False, "entity": None, "max_temp": 18.0},
    "learning": {"enabled": False, "preheat": True, "coast": True, "max_lead": 120, "coast_margin": 0.3, "min_samples": 3, "coast_min_block": 45},
    "warnings": {"enabled": True, "notify": False, "unreachable_hours": 3, "unavailable_minutes": 30, "mismatch": 2.0,
                 "battery": False, "battery_percent": 20, "battery_voltage": 2.4},
    # heats rooms that are off (or set lower) when they get too cold; checked in check_settings
    "frost": {"enabled": False, "min_temp": 10.0, "notify": True},
    "log": {"days": 7},  # how many days the Log tab keeps (1 to 30), kept across restarts
    "boost": {"enabled": True, "offset": 2.0, "minutes": 60, "fallback": 20.0},  # one-tap boost on the Overview
}


@dataclass
class Settings:
    """Global settings."""

    season_start: tuple[int, int] = (10, 1)
    season_end: tuple[int, int] = (4, 30)
    away_reset_time: str = "13:00"
    away_profile: str | None = None  # profile used while away; None = rooms off
    cutoff: CutoffSettings = field(default_factory=CutoffSettings)
    person_entities: list[str] = field(default_factory=list)  # together one household (engine/household.py)
    presence_rules: list[PresenceRule] = field(default_factory=list)
    notify_enabled: bool = False
    notify_service: str | None = None  # e.g. notify.mobile_app_x; None = persistent notification
    features: dict[str, dict[str, Any]] = field(default_factory=dict)

    def feature(self, name: str) -> dict[str, Any]:
        """The settings of an optional feature, with defaults filled in."""
        return {**FEATURE_DEFAULTS.get(name, {}), **self.features.get(name, {})}


@dataclass
class State:
    """Runtime state that must survive restarts."""

    active_profile: str | None = None
    previous_profile: str | None = None
    away_resume: str | None = None  # ISO datetime
    off_by_us: list[str] = field(default_factory=list)  # room ids whose thermostat Thermoplan switched off
    holds: list[dict] = field(default_factory=list)  # running holds / boosts, see controller.Hold
    fan_on_by_us: list[str] = field(default_factory=list)  # fan entity ids Thermoplan turned on
    # Presence rules, see presence.PresenceMixin: {"persons": [...], "state": last known household state,
    # "pending": None | {"from": state before, "since": ISO datetime} while a delayed switch waits}
    presence: dict[str, Any] = field(default_factory=dict)


MAX_STATS_DAYS = 800  # days of heating statistics kept per room


@dataclass
class StoreData:
    """Everything kept in the Thermoplan store."""

    profiles: list[str] = field(default_factory=list)
    schedules: dict[str, Schedule] = field(default_factory=dict)
    # room id -> {profile -> schedule name}
    room_plans: dict[str, dict[str, str]] = field(default_factory=dict)
    settings: Settings = field(default_factory=Settings)
    state: State = field(default_factory=State)
    # room id -> {"samples": [Sample dicts], "heatups": [results of preheating, see engine.accuracy]};
    # what was learned about how fast rooms heat and cool, and how well preheating worked
    learning: dict[str, dict] = field(default_factory=dict)
    # room id -> {"YYYY-MM-DD": minutes of heating}; kept long term for the heating statistics
    stats: dict[str, dict[str, float]] = field(default_factory=dict)
    stats_seeded: bool = False  # recent days were filled in from the recorder once


# Version of the stored data (``thermoplan`` store). Bump the minor version for additive changes and
# the major version for breaking ones, and add a step to ``migrate_store``.
STORE_VERSION = 1
STORE_MINOR_VERSION = 1


def migrate_store(old_major: int, old_minor: int, data: dict[str, Any] | None) -> dict[str, Any]:
    """Bring stored data from an older store version up to the current one.

    1.1 is the first format, so there is nothing to convert yet. Unknown keys need no step here:
    ``store_from_dict`` ignores them, so data written by a newer version still loads.
    """
    return dict(data or {})


def _known(cls: type, data: dict[str, Any] | None) -> dict[str, Any]:
    """Only the keys ``cls`` knows, so stored fields from other versions do not break loading."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in (data or {}).items() if k in names}


def _presence_rules(raw: list[Any] | None) -> list[PresenceRule]:
    rules = []
    for r in raw or []:
        if isinstance(r, dict) and r.get("state") is not None and r.get("profile") is not None:
            rules.append(PresenceRule(**_known(PresenceRule, r)))
    return rules


def _person_entities(s: dict[str, Any]) -> list[Any]:
    """The persons without duplicates; data from before 0.17 has a single ``person_entity``.

    Entries are not checked here, so ``check_settings`` can reject them.
    """
    raw = s.get("person_entities")
    if raw is None:
        raw = [s["person_entity"]] if s.get("person_entity") else []
    if not isinstance(raw, list):
        raise TypeError(f"person_entities is not a list: {raw!r}")
    persons: list[Any] = []
    for entity in raw:
        if entity not in persons:
            persons.append(entity)
    return persons


def schedule_to_dict(schedule: Schedule) -> dict[str, Any]:
    return {
        "name": schedule.name,
        "default_target": schedule.default_target,
        "days": {
            str(day): [[b.start, b.end, b.target] for b in blocks]
            for day, blocks in schedule.days.items()
        },
    }


def schedule_from_dict(data: dict[str, Any]) -> Schedule:
    return Schedule(
        name=data["name"],
        default_target=data.get("default_target"),
        days={
            int(day): tuple(Block(s, e, t) for s, e, t in blocks)
            for day, blocks in data.get("days", {}).items()
        },
    )


def settings_to_dict(s: Settings) -> dict[str, Any]:
    return {
        "season_start": list(s.season_start),
        "season_end": list(s.season_end),
        "away_reset_time": s.away_reset_time,
        "away_profile": s.away_profile,
        "cutoff": vars(s.cutoff).copy(),
        "person_entities": list(s.person_entities),
        # Read by versions before 0.17 (one person only), e.g. after a downgrade.
        "person_entity": s.person_entities[0] if s.person_entities else None,
        "presence_rules": [vars(r).copy() for r in s.presence_rules],
        "notify_enabled": s.notify_enabled,
        "notify_service": s.notify_service,
        "features": {k: dict(v) for k, v in s.features.items()},
    }


def _fits(value: Any, default: Any) -> bool:
    """Whether ``value`` can stand in for ``default``; a default of None is an optional entity id."""
    if default is None:
        return value is None or isinstance(value, str)
    if isinstance(default, (bool, str)):
        return isinstance(value, type(default))
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def check_settings(settings: Settings) -> None:
    """Raise ``ValueError`` for values the controller cannot work with.

    For new settings (editor, restore) only: stored ones are loaded unchecked, so an old bad value
    never blocks the setup.
    """
    for name in ("season_start", "season_end"):
        if not valid_month_day(value := getattr(settings, name)):
            raise ValueError(f"{name} is not a [month, day] date: {value!r}")
    try:
        time.fromisoformat(settings.away_reset_time)
    except (TypeError, ValueError) as err:
        raise ValueError(f"away_reset_time is not a time: {settings.away_reset_time!r}") from err
    for person in settings.person_entities:
        if not (isinstance(person, str) and re.fullmatch(r"person\.\w+", person)):
            raise ValueError(f"person_entities has an entry that is not a person: {person!r}")
    service = settings.notify_service
    if service and not (isinstance(service, str) and re.fullmatch(r"(notify|persistent_notification)\.\w+", service)):
        raise ValueError(f"notify_service is not a notify service: {service!r}")
    groups = [(name, settings.feature(name), defaults) for name, defaults in FEATURE_DEFAULTS.items()]
    cutoff_defaults = vars(CutoffSettings())
    if settings.cutoff.threshold is not None:
        cutoff_defaults["threshold"] = 0.0  # an optional number, not an entity id
    groups.append(("cutoff", vars(settings.cutoff), cutoff_defaults))
    for group, values, defaults in groups:
        for key, default in defaults.items():
            if not _fits(values[key], default):
                raise ValueError(f"{group}.{key} has an invalid value: {values[key]!r}")
    low, high = FROST_RANGE
    if not low <= (value := settings.feature("frost")["min_temp"]) <= high:
        raise ValueError(f"frost.min_temp is not between {low:g} and {high:g}: {value!r}")


def settings_from_dict(s: dict[str, Any]) -> Settings:
    return Settings(
        season_start=tuple(s.get("season_start", (10, 1))),
        season_end=tuple(s.get("season_end", (4, 30))),
        away_reset_time=s.get("away_reset_time", "13:00"),
        away_profile=s.get("away_profile"),
        cutoff=CutoffSettings(**_known(CutoffSettings, s.get("cutoff"))),
        person_entities=_person_entities(s),
        presence_rules=_presence_rules(s.get("presence_rules")),
        notify_enabled=bool(s.get("notify_enabled", False)),
        notify_service=s.get("notify_service"),
        features={k: dict(v) for k, v in (s.get("features") or {}).items()},
    )


def store_to_dict(data: StoreData) -> dict[str, Any]:
    return {
        "profiles": data.profiles,
        "schedules": {n: schedule_to_dict(v) for n, v in data.schedules.items()},
        "room_plans": data.room_plans,
        "settings": settings_to_dict(data.settings),
        "state": vars(data.state).copy(),
        "learning": data.learning,
        "stats": data.stats,
        "stats_seeded": data.stats_seeded,
    }


def store_from_dict(raw: dict[str, Any]) -> StoreData:
    raw_settings = dict(raw.get("settings") or {})
    if not isinstance(raw_settings.get("person_entities"), list):
        raw_settings.pop("person_entities", None)  # never blocks the setup, see check_settings
    settings = settings_from_dict(raw_settings)
    settings.person_entities = [e for e in settings.person_entities if isinstance(e, str)]
    return StoreData(
        profiles=list(raw.get("profiles", [])),
        schedules={n: schedule_from_dict(v) for n, v in raw.get("schedules", {}).items()},
        room_plans={k: dict(v) for k, v in raw.get("room_plans", {}).items()},
        settings=settings,
        state=State(**_known(State, raw.get("state"))),
        learning={k: dict(v) for k, v in (raw.get("learning") or {}).items()},
        stats={k: dict(v) for k, v in (raw.get("stats") or {}).items()},
        stats_seeded=bool(raw.get("stats_seeded", False)),
    )


def _opt_float(value: Any) -> float | None:
    return None if value is None or value == "" else float(value)


OFF_HVAC = "hvac_off"
OFF_FIXED = "fixed"
CUTOFF_GLOBAL = "global"
CUTOFF_ROOM = "room"
CUTOFF_NONE = "off"


@dataclass
class RoomConfig:
    """Per-room settings, stored in the room's config subentry."""

    id: str
    name: str
    climate_entity: str
    off_mode: str = OFF_HVAC
    off_target: float = 4.5
    override_minutes: int = 60
    window_sensors: list[str] = field(default_factory=list)
    cutoff_scope: str = CUTOFF_GLOBAL
    cutoff: CutoffSettings = field(default_factory=CutoffSettings)
    # optional features, each with its own on/off switch so an entity can stay configured while switched off
    adjust_enabled: bool = False
    adjust: float = 0.0
    limits_enabled: bool = False
    min_temp: float | None = None
    max_temp: float | None = None
    occupancy_enabled: bool = False
    occupancy_entity: str | None = None
    occ_present_type: str = "none"  # none | offset | profile | schedule
    occ_present_value: Any = None
    occ_absent_type: str = "none"
    occ_absent_value: Any = None
    window_enabled: bool = True
    window_mode: str = "off"  # off (switch off) | lower (to window_target) | observe (only log)
    window_target: float = 15.0
    window_open_delay: int = 0  # minutes the window must be open before acting
    window_too_long: int = 0  # minutes after which an open window is reported (0 = never)
    window_notify: bool = False
    real_enabled: bool = False
    real_entity: str | None = None  # the real thermostat behind e.g. Better Thermostat
    learn_enabled: bool = True  # take part in learning (preheating / coasting) when it is switched on globally
    extra_climates: list[str] = field(default_factory=list)  # more thermostats in the same room
    temp_sensor_enabled: bool = False
    temp_sensor: str | None = None  # external room temperature, used for display, learning and warnings
    occ_present_delay: int = 0  # minutes the room must be occupied before the present action applies
    occ_absent_delay: int = 0  # minutes the room must be empty before the absent action applies
    fan_enabled: bool = False  # optional fan that moves the warm air down (destratification)
    fan_entity: str | None = None
    fan_trigger: str = "season"  # season | heating
    fan_run_on: int = 10  # minutes after heating stops (trigger heating)
    fan_on_minutes: int = 0  # 0 = continuous, else on this long every fan_every_minutes
    fan_every_minutes: int = 30
    fan_speed: int = 30  # percentage
    fan_preset: str | None = None  # preset mode instead of the percentage
    fan_direction: str | None = None  # forward | reverse | None (not set)
    fan_boost_enabled: bool = False  # faster while preheating
    fan_boost_speed: int = 60
    fan_occupancy: bool = False  # off while the room is empty (needs the occupancy feature)
    fan_quiet_enabled: bool = False
    fan_quiet_start: int = 1320  # minutes of the day, may cross midnight
    fan_quiet_end: int = 420
    fan_low_target_run: bool = False  # also run while the target is below fan_min_target
    fan_min_target: float = 19.0
    fan_manual_minutes: int = 60  # leave the fan alone this long after a change Thermoplan did not make

    @property
    def climates(self) -> list[str]:
        """All thermostats of the room, the main one first."""
        return list(dict.fromkeys([self.climate_entity, *self.extra_climates]))

    @classmethod
    def from_data(cls, room_id: str, name: str, data: dict[str, Any]) -> RoomConfig:
        cutoff = CutoffSettings(
            enabled=True,
            outdoor_sensor=data.get("outdoor_sensor"),
            weather_entity=data.get("weather_entity"),
            off_after_minutes=int(data.get("off_after_minutes", 30)),
            on_after_minutes=int(data.get("on_after_minutes", 10)),
            offset=float(data.get("offset", 0.0)),
            threshold=(
                float(data["threshold"]) if data.get("threshold") is not None else None
            ),
        )
        return cls(
            id=room_id,
            name=name,
            climate_entity=data["climate_entity"],
            off_mode=data.get("off_mode", OFF_HVAC),
            off_target=float(data.get("off_target", 4.5)),
            override_minutes=int(data.get("override_minutes", 60)),
            window_sensors=list(data.get("window_sensors", [])),
            cutoff_scope=data.get("cutoff_scope", CUTOFF_GLOBAL),
            cutoff=cutoff,
            adjust_enabled=bool(data.get("adjust_enabled", False)),
            adjust=float(data.get("adjust") or 0.0),
            limits_enabled=bool(data.get("limits_enabled", False)),
            min_temp=_opt_float(data.get("min_temp")),
            max_temp=_opt_float(data.get("max_temp")),
            occupancy_enabled=bool(data.get("occupancy_enabled", False)),
            occupancy_entity=data.get("occupancy_entity") or None,
            occ_present_type=data.get("occ_present_type", "none"),
            occ_present_value=data.get("occ_present_value"),
            occ_absent_type=data.get("occ_absent_type", "none"),
            occ_absent_value=data.get("occ_absent_value"),
            window_enabled=bool(data.get("window_enabled", True)),
            window_mode=data.get("window_mode", "off"),
            window_target=float(data.get("window_target", 15.0)),
            window_open_delay=int(data.get("window_open_delay", 0)),
            window_too_long=int(data.get("window_too_long", 0)),
            window_notify=bool(data.get("window_notify", False)),
            real_enabled=bool(data.get("real_enabled", False)),
            real_entity=data.get("real_entity") or None,
            learn_enabled=bool(data.get("learn_enabled", True)),
            extra_climates=[e for e in (data.get("extra_climates") or []) if e],
            temp_sensor_enabled=bool(data.get("temp_sensor_enabled", False)),
            temp_sensor=data.get("temp_sensor") or None,
            occ_present_delay=int(data.get("occ_present_delay") or 0),
            occ_absent_delay=int(data.get("occ_absent_delay") or 0),
            fan_enabled=bool(data.get("fan_enabled", False)),
            fan_entity=data.get("fan_entity") or None,
            fan_trigger=data.get("fan_trigger") or "season",
            fan_run_on=int(data.get("fan_run_on", 10)),
            fan_on_minutes=int(data.get("fan_on_minutes", 0)),
            fan_every_minutes=int(data.get("fan_every_minutes", 30)),
            fan_speed=int(data.get("fan_speed", 30)),
            fan_preset=data.get("fan_preset") or None,
            fan_direction=data.get("fan_direction") or None,
            fan_boost_enabled=bool(data.get("fan_boost_enabled", False)),
            fan_boost_speed=int(data.get("fan_boost_speed", 60)),
            fan_occupancy=bool(data.get("fan_occupancy", False)),
            fan_quiet_enabled=bool(data.get("fan_quiet_enabled", False)),
            fan_quiet_start=int(data.get("fan_quiet_start", 1320)),
            fan_quiet_end=int(data.get("fan_quiet_end", 420)),
            fan_low_target_run=bool(data.get("fan_low_target_run", False)),
            fan_min_target=float(data.get("fan_min_target", 19.0)),
            fan_manual_minutes=int(data.get("fan_manual_minutes", 60)),
        )

    @property
    def fan(self) -> str | None:
        """The fan entity when the fan feature is on."""
        return self.fan_entity if self.fan_enabled and self.fan_entity else None


@dataclass(frozen=True)
class EntityRef:
    """One entity Thermoplan is configured to use; ``kind`` is the setting (also the repair translation key)."""

    kind: str
    entity: str
    room_id: str | None = None
    room_name: str | None = None


def entity_references(settings: Settings, rooms: list[RoomConfig]) -> list[EntityRef]:
    """Every entity in use by the current configuration (switched-off features are skipped)."""
    refs: list[EntityRef] = []
    refs += [EntityRef("person", person) for person in settings.person_entities]
    if settings.cutoff.enabled:
        refs += [EntityRef(k, e) for k, e in (("outdoor_sensor", settings.cutoff.outdoor_sensor),
                                               ("weather", settings.cutoff.weather_entity)) if e]
    for name in ("workday", "holiday", "free_calendar", "calendar_away", "forecast"):
        feature = settings.feature(name)
        if feature.get("enabled") and feature.get("entity"):
            refs.append(EntityRef(name, feature["entity"]))
    for room in rooms:
        pairs: list[tuple[str, str | None]] = [("thermostat", e) for e in room.climates]
        if room.window_enabled:
            pairs += [("window_sensor", e) for e in room.window_sensors]
        if room.occupancy_enabled:
            pairs.append(("occupancy", room.occupancy_entity))
        if room.real_enabled:
            pairs.append(("real_thermostat", room.real_entity))
        if room.temp_sensor_enabled:
            pairs.append(("temp_sensor", room.temp_sensor))
        if room.fan:
            pairs.append(("fan", room.fan))
        if room.cutoff_scope == CUTOFF_ROOM and room.cutoff.enabled:
            pairs += [("room_outdoor_sensor", room.cutoff.outdoor_sensor), ("room_weather", room.cutoff.weather_entity)]
        refs += [EntityRef(k, e, room.id, room.name) for k, e in pairs if e]
    return refs
