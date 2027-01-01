"""Runtime controller: evaluates every room and applies targets to thermostats."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from types import MappingProxyType
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .engine import away
from .engine.adjust import adjust
from .engine import learning as learn
from .engine.occupancy import occupied
from .engine.cutoff import OutdoorCutoff
from .engine.decision import Reason, decide
from .engine.schedule import Resolved, Schedule, resolve
from .engine.season import in_season
from .model import (
    CUTOFF_GLOBAL,
    CUTOFF_NONE,
    CutoffSettings,
    RoomConfig,
    Settings,
    StoreData,
    settings_to_dict,
    store_to_dict,
)
from .backup import RestorePlan, build_export, forget_rooms, merge_history
from .const import DOMAIN, HOLD_MAX_OFFSET, HOLD_MAX_TEMP, HOLD_MIN_TEMP
from .schedy_import import ImportResult
from .room_state import dump_room, restore_room
from .store import LogStore, RoomStateStore, ThermoplanStore
from .checks import WarningsMixin
from .fans import FanMixin
from .frost import FrostMixin
from .features import GlobalFeaturesMixin
from .heating import HeatingStatsMixin
from .learner import LearningMixin
from .presence import PresenceMixin
from .runtime import (  # Hold and local_now are imported from here by other modules and the tests
    EVAL_INTERVAL,
    LOG_MAX_EVENTS,
    STARTUP_GRACE,
    Hold,
    RoomRuntime,
    local_now,
)
from .runtime import LOGGER as _LOGGER
from .thermostats import ThermostatMixin

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry


def _hm(minutes: int) -> str:
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def _block_text(block: tuple[int, int] | None) -> str:
    if block is None:
        return ""
    start, end = block
    return f", block {_hm(start)}-{_hm(end)}{' (+1 day)' if end >= 1440 else ''}"


REASON_TEXT = {
    Reason.WINDOW: "a window is open",
    Reason.OUTSIDE_SEASON: "outside the heating season",
    Reason.AWAY: "away period (no away profile set)",
    Reason.OUTDOOR_CUTOFF: "outdoor cutoff",
    Reason.FORECAST: "the forecast is warm",
    Reason.HOLD: "hold",
    Reason.SCHEDULE_OFF: "the schedule says off",
    Reason.SCHEDULE: "schedule",
    Reason.FROST: "frost protection",
    Reason.DEFAULT: "no block is active, using the schedule's default",
}


class Controller(
    WarningsMixin,
    PresenceMixin,
    LearningMixin,
    ThermostatMixin,
    HeatingStatsMixin,
    GlobalFeaturesMixin,
    FrostMixin,
    FanMixin,
):
    """Owns the data and drives all rooms."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.data = StoreData()
        self.rooms: dict[str, RoomConfig] = {}
        self.runtime: dict[str, RoomRuntime] = {}
        self.season_active = False
        self._store = ThermoplanStore(hass)
        self._log_store = LogStore(hass)
        self._room_store = RoomStateStore(hass)
        self._room_states: dict[str, dict] = {}  # as last stored
        self._stopped = False
        self._listeners: list[Callable[[], None]] = []
        self.events: deque[dict] = deque(maxlen=LOG_MAX_EVENTS)
        self._last_season: bool | None = None
        self._last_away: bool | None = None
        self.free_day = False
        self.free_reason = ""
        self._last_free: str | None = None
        self._stats_saved: datetime | None = None
        self._stats_unsaved = False
        self._started_at: datetime | None = None
        self.calendar_away = False
        self.calendar_away_end: datetime | None = None
        self.calendar_away_text = ""
        self.forecast_warm = False
        self.forecast_max: float | None = None
        self._forecast_at: datetime | None = None
        self._forecast_failed = False
        self._presence_cancel: Callable[[], None] | None = None
        self._household: tuple[str, list[str]] = ("unknown", [])  # state, persons without a known state
        self.holds: list[Hold] = []
        self.models: dict[str, learn.Model] = {}
        self.warnings: dict[str, str] = {}  # id -> text in Home Assistant's language
        self.warnings_logged: dict[str, str] = {}  # the same in English, for the log
        self._unsubs: list[Callable[[], None]] = []

    def log(self, message: str, room: str | None = None, level: int = logging.INFO, kind: str | None = None) -> dict:
        """Record an event for the Log tab and the Home Assistant log; returns the event."""
        event = {"time": dt_util.now().isoformat(timespec="seconds"), "room": room, "message": message}
        if kind:
            event["kind"] = kind
        self.events.append(event)
        self._log_store.schedule_save(self._log_snapshot)
        _LOGGER.log(level, "%s%s", f"[{room}] " if room else "", message)
        return event

    # --- lifecycle -------------------------------------------------------

    def _log_days(self) -> int:
        try:
            return max(1, min(30, int(self.data.settings.feature("log")["days"])))
        except (KeyError, TypeError, ValueError):
            return 7

    def _log_snapshot(self) -> list[dict]:
        """Events younger than the configured number of days, oldest first."""
        cutoff = (dt_util.now() - timedelta(days=self._log_days())).isoformat(timespec="seconds")
        while self.events and self.events[0]["time"] < cutoff:
            self.events.popleft()
        return list(self.events)

    def events_between(self, start: datetime | None, end: datetime | None) -> list[dict]:
        """Events in a period (either end open), newest first."""
        def aware(value: datetime | None) -> datetime | None:
            if value is not None and value.tzinfo is None:
                return value.replace(tzinfo=dt_util.get_default_time_zone())
            return value

        start, end = aware(start), aware(end)
        out = []
        for event in reversed(self.events):
            try:
                at = aware(datetime.fromisoformat(event["time"]))
            except (KeyError, ValueError):
                continue
            if (end is None or at <= end) and (start is None or at >= start):
                out.append(event)
            elif start is not None and at < start:
                break
        return out

    async def async_flush_log(self) -> None:
        await self._log_store.async_save(self._log_snapshot())

    async def async_load(self) -> None:
        self.data = await self._store.async_load()
        self.events.extend(await self._log_store.async_load())  # earlier events, before this start
        self._room_states = await self._room_store.async_load()
        profile_gone = self.data.state.active_profile not in self.data.profiles
        if profile_gone:
            self.data.state.active_profile = (
                self.data.profiles[0] if self.data.profiles else None
            )
        self.rooms = {
            sub.subentry_id: RoomConfig.from_data(sub.subentry_id, sub.title, dict(sub.data))
            for sub in self.entry.subentries.values()
            if sub.subentry_type == "room"
        }
        # Rooms can also be deleted on Home Assistant's integration page, without async_delete_room.
        forget_rooms(self.data, self.rooms)
        for room in self.rooms.values():
            cutoff = self._cutoff_for(room)
            rt = self.runtime[room.id] = RoomRuntime(cutoff=self._make_cutoff(cutoff))
            for part in restore_room(self._room_states.get(room.id, {}), room, cutoff, rt, local_now()):
                self.log(f"Skipped unreadable stored state: {part}", room.name, logging.WARNING)
            if profile_gone:
                rt.override = None  # another profile applies now, which wins over manual changes
        self.models = {room.id: self._fit(room.id) for room in self.rooms.values()}
        self.holds = []
        for raw in self.data.state.holds:
            try:
                self.holds.append(Hold.from_dict(raw))
            except (AttributeError, KeyError, TypeError, ValueError) as err:
                self.log(f"Skipped an unreadable stored hold: {type(err).__name__}: {err}", level=logging.WARNING)

    @callback
    def async_start(self) -> None:
        self._started_at = local_now()
        climate = {entity for room in self.rooms.values() for entity in room.climates}
        other: set[str] = set(self.data.settings.person_entities)
        for name in ("workday", "holiday", "free_calendar", "calendar_away", "forecast"):
            feature = self.data.settings.feature(name)
            if feature.get("entity"):
                other.add(feature["entity"])
        for room in self.rooms.values():
            cutoff = self._cutoff_for(room)
            other.update(room.window_sensors)
            other.update(filter(None, [room.occupancy_entity if room.occupancy_enabled else None, room.real_entity if room.real_enabled else None, room.temp_sensor if room.temp_sensor_enabled else None]))
            other.update(filter(None, [cutoff.outdoor_sensor, cutoff.weather_entity]))
        if climate:
            self._unsubs.append(
                async_track_state_change_event(self.hass, list(climate), self._climate_changed)
            )
        if other:
            self._unsubs.append(
                async_track_state_change_event(self.hass, list(other), self._other_changed)
            )
        self._unsubs.append(async_track_time_interval(self.hass, self._tick, EVAL_INTERVAL))
        self._unsubs.append(self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self.async_save_stats))
        async_at_started(self.hass, self._tick)
        self.log(
            f"Started with {len(self.rooms)} room(s), profile '{self.data.state.active_profile}'"
        )
        self._start_presence()

    @callback
    def async_stop(self) -> None:
        self._stopped = True
        self._cancel_presence_timer()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    def _dump_rooms(self) -> dict[str, dict]:
        return {room_id: raw for room_id, rt in self.runtime.items() if (raw := dump_room(rt))}

    @callback
    def _keep_room_states(self) -> None:
        """Store manual changes, open windows and cutoffs when they changed since the last time."""
        states = self._dump_rooms()
        if states != self._room_states and not self._stopped:
            self._room_states = states
            self._room_store.schedule_save(self._dump_rooms)

    async def async_save_room_states(self) -> None:
        """Before a reload: the next controller reads them from the store."""
        await self._room_store.async_save(self._dump_rooms())

    def _starting(self, now: datetime) -> bool:
        return self._started_at is None or now - self._started_at < STARTUP_GRACE

    # --- listeners for entities -----------------------------------------

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    # --- public actions ---------------------------------------------------

    async def async_set_profile(self, profile: str, source: str = "user") -> None:
        if profile not in self.data.profiles:
            return
        if source != "user" and profile == self.data.state.active_profile:
            return  # a presence rule that changes nothing must not wipe manual changes
        cleared = sum(1 for rt in self.runtime.values() if rt.override is not None)
        self.log(
            f"Profile changed from '{self.data.state.active_profile}' to '{profile}' ({source})"
            + (f"; {cleared} manual change(s) cleared" if cleared else "")
        )
        self.data.state.active_profile = profile
        for rt in self.runtime.values():
            rt.override = None  # an explicit profile change wins over manual changes
            rt.take_control = True
        await self._store.async_save(self.data)
        await self.async_evaluate()

    async def async_clear_overrides(self, room_id: str | None = None) -> None:
        """Drop manual overrides (one room, or all) so the schedule applies again."""
        if room_id is None:
            self.log("Reset requested for all rooms")
        for rid, rt in self.runtime.items():
            if room_id is None or rid == room_id:
                notes = ["manual change cleared"] if rt.override is not None else []
                off = self._off_not_ours(self.rooms[rid])
                if off:
                    notes.append(
                        f"{', '.join(off)} is off (not switched off by Thermoplan) and is switched on again "
                        "if the plan wants a temperature"
                    )
                if notes or room_id is not None:
                    self.log(f"Reset: {'; '.join(notes) or 'no manual change to clear'}", self.rooms[rid].name)
                rt.override = None
                rt.take_control = True
        await self.async_cancel_holds(None if room_id is None else [room_id], evaluate=False)
        await self.async_evaluate()

    # --- hold / boost ---------------------------------------------------------

    def room_ids(self, names: list[str] | None) -> list[str] | None:
        """Room ids for room names (None = every room). Unknown names raise ValueError."""
        if not names:
            return None
        by_name = {r.name.casefold(): r.id for r in self.rooms.values()}
        missing = [n for n in names if n.casefold() not in by_name]
        if missing:
            raise ValueError(f"Unknown room(s): {', '.join(missing)}")
        return [by_name[n.casefold()] for n in names]

    def _hold_for(self, room_id: str) -> Hold | None:
        now = local_now()
        active = [h for h in self.holds if h.covers(room_id) and h.until > now]
        return max(active, key=lambda h: h.started) if active else None

    async def _save_holds(self) -> None:
        self.data.state.holds = [h.to_dict() for h in self.holds]
        await self._store.async_save(self.data)

    def target_range(self, room: RoomConfig) -> tuple[float, float]:
        """Targets the room's thermostats accept: the safe hold range narrowed by their min_temp/max_temp."""
        low, high = HOLD_MIN_TEMP, HOLD_MAX_TEMP
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is None:
                continue
            try:
                low = max(low, float(state.attributes["min_temp"]))
            except (KeyError, TypeError, ValueError):
                pass
            try:
                high = min(high, float(state.attributes["max_temp"]))
            except (KeyError, TypeError, ValueError):
                pass
        return (low, high) if low <= high else (HOLD_MIN_TEMP, HOLD_MAX_TEMP)

    def check_hold(self, room_ids: list[str] | None, mode: str, value: float) -> None:
        """Raise ServiceValidationError when a hold value is outside the safe or the thermostats' range."""
        if mode == "offset":
            if not abs(value) <= HOLD_MAX_OFFSET:  # written this way round so that NaN is rejected too
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="offset_out_of_range",
                    translation_placeholders={"value": f"{value:g}", "max": f"{HOLD_MAX_OFFSET:g}"},
                )
            return
        for room_id in room_ids if room_ids is not None else list(self.rooms):
            room = self.rooms[room_id]
            low, high = self.target_range(room)
            if not low <= value <= high:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="temperature_out_of_range",
                    translation_placeholders={"value": f"{value:g}", "room": room.name, "min": f"{low:g}", "max": f"{high:g}"},
                )

    async def async_hold(self, room_ids: list[str] | None, mode: str, value: float, minutes: int) -> None:
        """Hold rooms at a fixed temperature, or raise them by an offset, for a while."""
        now = local_now()
        # a new hold replaces an older one for the same rooms
        for existing in list(self.holds):
            if existing.rooms == room_ids:
                self.holds.remove(existing)
        self.holds.append(Hold(room_ids, mode, float(value), now, now + timedelta(minutes=minutes)))
        names = "all rooms" if room_ids is None else ", ".join(self.rooms[i].name for i in room_ids)
        what = f"{value:g} °C" if mode == "fixed" else f"{value:+g} °C"
        self.log(f"Hold started for {names}: {what} for {minutes} min")
        await self._save_holds()
        await self.async_evaluate()

    async def async_cancel_holds(self, room_ids: list[str] | None = None, evaluate: bool = True) -> None:
        """Cancel holds for some rooms (None = all)."""
        changed = False
        for existing in list(self.holds):
            if room_ids is None:
                self.holds.remove(existing)
                changed = True
            elif any(existing.covers(r) for r in room_ids):
                remaining = [r for r in (existing.rooms if existing.rooms is not None else list(self.rooms)) if r not in room_ids]
                changed = True
                if remaining:
                    existing.rooms = remaining
                else:
                    self.holds.remove(existing)
        if changed:
            who = "all rooms" if room_ids is None else ", ".join(self.rooms[r].name for r in room_ids if r in self.rooms)
            self.log(f"Hold cancelled for {who}")
            await self._save_holds()
        if evaluate:
            await self.async_evaluate()

    async def async_set_away_days(self, days: int) -> None:
        reset = time.fromisoformat(self.data.settings.away_reset_time)
        resume = away.resume_at(local_now(), days, reset)
        self.data.state.away_resume = resume.isoformat() if resume else None
        self.log(f"Away until {resume:%Y-%m-%d %H:%M}" if resume else "Away period cleared")
        await self._store.async_save(self.data)
        await self.async_evaluate()

    async def async_set_away_until(self, until: date | None) -> None:
        """Away until a date; heating resumes on that date at the reset time."""
        reset = time.fromisoformat(self.data.settings.away_reset_time)
        resume = datetime.combine(until, reset) if until else None
        if resume is not None and resume <= local_now():
            resume = None
        self.data.state.away_resume = resume.isoformat() if resume else None
        self.log(f"Away until {resume:%Y-%m-%d %H:%M}" if resume else "Away period cleared")
        await self._store.async_save(self.data)
        await self.async_evaluate()

    @property
    def away_days(self) -> int:
        return away.remaining_days(local_now(), self._resume())

    @property
    def away_until(self) -> date | None:
        resume = self._resume()
        return resume.date() if resume and away.is_away(local_now(), resume) else None

    @property
    def away_active(self) -> bool:
        return away.is_away(local_now(), self._resume()) or self.calendar_away

    @property
    def away_info(self) -> dict:
        """Where the away state comes from, for the Away sensor."""
        resume = self._resume()
        if away.is_away(local_now(), resume):
            return {"source": "manual", "until": resume.isoformat()}
        if self.calendar_away:
            return {
                "source": "calendar",
                "event": self.calendar_away_text,
                "until": self.calendar_away_end.isoformat() if self.calendar_away_end else None,
            }
        return {"source": None, "until": None}

    # --- editing (used by the websocket API and options flow) ----------------

    def snapshot(self) -> dict:
        """Everything the editor needs."""
        data = store_to_dict(self.data)
        data["rooms"] = [
            {"id": r.id, "name": r.name, **dict(self.entry.subentries[r.id].data)}
            for r in self.rooms.values()
        ]
        data["holds"] = [
            {**h.to_dict(), "room_names": [self.rooms[i].name for i in (h.rooms or self.rooms) if i in self.rooms]}
            for h in self.holds
        ]
        return data

    async def _save_and_reload(self) -> None:
        """Persist and rebuild listeners (needed when profiles or settings change)."""
        await self._store.async_save(self.data)
        self.hass.config_entries.async_schedule_reload(self.entry.entry_id)

    async def async_set_profiles(
        self, profiles: list[str], renames: dict[str, str] | None = None
    ) -> None:
        """Replace the profile list; ``renames`` (old -> new) keeps plans, rules and selection."""
        self.log("Profiles changed: " + ", ".join(profiles) + (f" (renamed: {renames})" if renames else ""))
        data = self.data
        for old, new in (renames or {}).items():
            for plan in data.room_plans.values():
                if old in plan:
                    plan[new] = plan.pop(old)
            if data.state.active_profile == old:
                data.state.active_profile = new
            if data.settings.away_profile == old:
                data.settings.away_profile = new
            for rule in data.settings.presence_rules:
                if rule.profile == old:
                    rule.profile = new
        data.profiles = profiles
        if data.settings.away_profile not in profiles:
            data.settings.away_profile = None
        for plan in data.room_plans.values():
            for name in [p for p in plan if p not in profiles]:
                del plan[name]
        # Never move a rule to another profile: leaving home could then start normal heating.
        for rule in [r for r in data.settings.presence_rules if r.profile not in profiles]:
            data.settings.presence_rules.remove(rule)
            before = f"'{rule.from_state}'" if rule.from_state else "any state"
            self.log(f"Presence rule from {before} to '{rule.state}' removed: its profile '{rule.profile}' no longer exists")
        await self._save_and_reload()

    async def async_set_schedule(self, schedule: Schedule) -> None:
        self.log(f"Schedule '{schedule.name}' saved")
        self.data.schedules[schedule.name] = schedule
        await self._store.async_save(self.data)
        await self.async_evaluate()

    async def async_delete_schedule(self, name: str) -> None:
        self.log(f"Schedule '{name}' deleted")
        self.data.schedules.pop(name, None)
        for plan in self.data.room_plans.values():
            for profile in [p for p, sched in plan.items() if sched == name]:
                del plan[profile]
        await self._store.async_save(self.data)
        await self.async_evaluate()

    async def async_set_room_plan(self, room_id: str, plan: dict[str, str]) -> None:
        self.log("Plan changed: " + (", ".join(f"{p} = {s}" for p, s in plan.items()) or "empty"), self.rooms[room_id].name if room_id in self.rooms else None)
        self.data.room_plans[room_id] = plan
        await self._store.async_save(self.data)
        await self.async_evaluate()

    async def async_set_settings(self, settings: Settings) -> None:
        old, new = settings_to_dict(self.data.settings), settings_to_dict(settings)
        changed = sorted(k for k in new if k != "features" and new[k] != old.get(k))
        for name, value in (new.get("features") or {}).items():
            if value != (old.get("features") or {}).get(name):
                changed.append(f"feature {name}")
        self.log("Settings changed" + (": " + ", ".join(changed) if changed else " (nothing different)"))
        self.data.settings = settings
        await self._save_and_reload()

    async def async_set_season(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        """Change only the heating season (from the card); saved and evaluated without a reload."""
        old = self.data.settings
        if (old.season_start, old.season_end) == (start, end):
            return
        self.log(
            f"Heating season changed: {old.season_start[1]}.{old.season_start[0]}. - {old.season_end[1]}.{old.season_end[0]}."
            f" -> {start[1]}.{start[0]}. - {end[1]}.{end[0]}."
        )
        self.data.settings = replace(old, season_start=start, season_end=end)
        await self._store.async_save(self.data)
        await self.async_evaluate()

    async def async_save_room(self, room_id: str | None, name: str, data: dict) -> str:
        """Create or update a room (a config subentry); the entry reloads afterwards."""
        changed = ""
        if room_id and room_id in self.entry.subentries:
            old = dict(self.entry.subentries[room_id].data)
            diff = sorted(k for k in set(old) | set(data) if old.get(k) != data.get(k))
            changed = ": " + ", ".join(diff) if diff else " (nothing different)"
        self.log(f"Room '{name}' {'updated' if room_id else 'created'}{changed}")
        if room_id:
            self.hass.config_entries.async_update_subentry(
                self.entry,
                self.entry.subentries[room_id],
                data=MappingProxyType(data),
                title=name,
            )
            return room_id
        subentry = ConfigSubentry(
            data=MappingProxyType(data), subentry_type="room", title=name, unique_id=None
        )
        self.hass.config_entries.async_add_subentry(self.entry, subentry)
        return subentry.subentry_id

    async def async_delete_room(self, room_id: str) -> None:
        self.log(f"Room '{self.rooms[room_id].name if room_id in self.rooms else room_id}' deleted")
        self.data.room_plans.pop(room_id, None)
        self.data.learning.pop(room_id, None)
        self.data.stats.pop(room_id, None)
        await self._store.async_save(self.data)
        self.hass.config_entries.async_remove_subentry(self.entry, room_id)

    async def async_import(
        self, result: ImportResult, create_rooms: bool, dry_run: bool = False
    ) -> dict:
        """Merge an imported Schedy configuration; returns a report. A dry run changes nothing."""
        data = self.data
        by_entity = {room.climate_entity: room.id for room in self.rooms.values()}
        report: dict = {
            "dry_run": dry_run,
            "profiles": result.profiles,
            "schedules": list(result.schedules),
            "rooms_matched": [],
            "rooms_created": [],
            "rooms_skipped": [],
            "warnings": list(result.warnings),
        }
        new_subentries: list[ConfigSubentry] = []
        plans: dict[str, dict[str, str]] = {}
        for room in result.rooms:
            if room.climate_entity in by_entity:
                room_id = by_entity[room.climate_entity]
                report["rooms_matched"].append(room.key)
            elif create_rooms and room.climate_entity:
                subentry = ConfigSubentry(
                    data=MappingProxyType(
                        {
                            "climate_entity": room.climate_entity,
                            "override_minutes": (
                                60 if room.override_minutes is None else room.override_minutes
                            ),
                        }
                    ),
                    subentry_type="room",
                    title=room.key.replace("_", " ").title(),
                    unique_id=None,
                )
                new_subentries.append(subentry)
                room_id = subentry.subentry_id
                report["rooms_created"].append(room.key)
            else:
                report["rooms_skipped"].append(room.key)
                continue
            plans[room_id] = dict(room.plan)
        if dry_run:
            return report

        for profile in result.profiles:
            if profile not in data.profiles:
                data.profiles.append(profile)
        data.schedules.update(result.schedules)
        data.room_plans.update(plans)

        await self._store.async_save(data)
        if new_subentries:
            # Adding a subentry reloads the entry, which picks up the saved store.
            for subentry in new_subentries:
                self.hass.config_entries.async_add_subentry(self.entry, subentry)
        else:
            self.hass.config_entries.async_schedule_reload(self.entry.entry_id)
        return report

    def room_list(self) -> list[dict]:
        """The rooms as ``{"id", "name", "data"}`` (data = the stored subentry data)."""
        return [
            {"id": r.id, "name": r.name, "data": dict(self.entry.subentries[r.id].data)}
            for r in self.rooms.values()
            if r.id in self.entry.subentries
        ]

    def export(self, include_history: bool = False) -> dict:
        """Profiles, schedules, rooms with plans and settings (and learned data, statistics) as one JSON document."""
        return build_export(
            self.data, self.room_list(), dt_util.now().isoformat(timespec="seconds"), include_history
        )

    def restore_warnings(self, plan: RestorePlan) -> list[str]:
        """Thermostats in the file that do not exist here (e.g. on a test instance)."""
        missing = []
        for room in plan.rooms:
            for entity in [room.data.get("climate_entity"), *(room.data.get("extra_climates") or [])]:
                if entity and self.hass.states.get(entity) is None:
                    missing.append(f"Room '{room.name}': {entity} does not exist here")
        return missing

    async def async_restore(self, plan: RestorePlan, dry_run: bool = False) -> dict:
        """Replace profiles, schedules, settings and rooms with an export; returns a report."""
        names = {r.id: r.name for r in self.rooms.values()}
        report = plan.report(names, dry_run)
        report["warnings"] += self.restore_warnings(plan)
        if dry_run:
            return report
        self.log(
            f"Restore: {len(plan.profiles)} profiles, {len(plan.schedules)} schedules, "
            f"{len(report['rooms_updated'])} rooms updated, {len(report['rooms_created'])} created, "
            f"{len(report['rooms_removed'])} removed, {len(report['warnings'])} warnings"
        )
        data = self.data
        data.profiles = list(plan.profiles)
        data.schedules = dict(plan.schedules)
        data.settings = plan.settings
        if data.state.active_profile != plan.active_profile:
            for rt in self.runtime.values():
                rt.override = None  # as in async_set_profile
        data.state.active_profile = plan.active_profile
        plans: dict[str, dict[str, str]] = dict(plan.keep)
        new_subentries: list[ConfigSubentry] = []
        updates: list[tuple[str, str, dict]] = []
        for room in plan.rooms:
            if room.target_id:
                updates.append((room.target_id, room.name, room.data))
                plans[room.target_id] = dict(room.plan)
                merge_history(data, room.target_id, room)
            else:
                subentry = ConfigSubentry(
                    data=MappingProxyType(room.data), subentry_type="room", title=room.name, unique_id=None
                )
                new_subentries.append(subentry)
                plans[subentry.subentry_id] = dict(room.plan)
                merge_history(data, subentry.subentry_id, room)
        data.room_plans = plans
        forget_rooms(data, plans)  # the removed rooms
        await self._store.async_save(data)

        # Every subentry change reloads the entry, which then picks up the saved store.
        changed = False
        for room_id, name, room_data in updates:
            changed |= self.hass.config_entries.async_update_subentry(
                self.entry, self.entry.subentries[room_id], data=MappingProxyType(room_data), title=name
            )
        for subentry in new_subentries:
            self.hass.config_entries.async_add_subentry(self.entry, subentry)
            changed = True
        for room_id in plan.remove:
            self.hass.config_entries.async_remove_subentry(self.entry, room_id)
            changed = True
        if not changed:
            self.hass.config_entries.async_schedule_reload(self.entry.entry_id)
        return report

    # --- evaluation -------------------------------------------------------

    async def _tick(self, _now: object = None) -> None:
        await self.async_evaluate()

    def _resume(self) -> datetime | None:
        raw = self.data.state.away_resume
        return datetime.fromisoformat(raw) if raw else None

    async def async_evaluate(self) -> None:
        now = local_now()
        resume = self._resume()
        if resume is not None and not away.is_away(now, resume):
            self.data.state.away_resume = None
            resume = None
            await self._store.async_save(self.data)
        expired = [h for h in self.holds if h.until <= now]
        if expired:
            self.holds = [h for h in self.holds if h.until > now]
            self.log("Hold ended, the schedule applies again")
            await self._save_holds()
        settings = self.data.settings
        self._update_calendar_away(now)
        self._update_free_day(now)
        await self._update_forecast(now)
        away_now = away.is_away(now, resume) or self.calendar_away
        self.season_active = in_season(now.date(), settings.season_start, settings.season_end)
        if self.season_active != self._last_season:
            if self._last_season is not None:
                self.log("Heating season started" if self.season_active else "Heating season ended")
            self._last_season = self.season_active
        if away_now != self._last_away:
            if self._last_away is not None:
                self.log("Away period started" if away_now else "Away period ended")
            self._last_away = away_now

        for room in self.rooms.values():
            await self._evaluate_room(room, now, away_now)
        await self._release_fans()
        self._check_real(now)
        self._check_bt_effect(now)
        await self._check_warnings(now)
        self._check_missing(now)
        self._keep_room_states()
        await self._record_stats(now)
        self._notify()

    # --- room readings ---------------------------------------------------------

    def device_window_open(self, room: RoomConfig) -> bool:
        """A thermostat of the room (e.g. Better Thermostat with its own window sensor) reports an open window."""
        for entity in room.climates:
            state = self.hass.states.get(entity)
            if state is not None and state.attributes.get("window_open") is True:
                return True
        return False

    def room_temperature(self, room: RoomConfig) -> float | None:
        """The external room sensor if set, else the average of the thermostats' own readings."""
        if room.temp_sensor_enabled and room.temp_sensor:
            state = self.hass.states.get(room.temp_sensor)
            try:
                if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                    return float(state.state)
            except ValueError:
                pass
        values: list[float] = []
        for entity in room.climates:
            state = self.hass.states.get(entity)
            try:
                if state is not None:
                    values.append(float(state.attributes["current_temperature"]))
            except (KeyError, TypeError, ValueError):
                continue
        return round(sum(values) / len(values), 1) if values else None

    def _settled_occupancy(self, room: RoomConfig, rt: RoomRuntime, raw: bool | None, now: datetime) -> bool | None:
        """Occupancy after the delays: a change counts only once it has lasted long enough."""
        if raw is None:
            return rt.occ_settled
        if raw != rt.occ_raw:
            rt.occ_raw, rt.occ_raw_since = raw, now
        if rt.occ_settled is None:
            rt.occ_settled = raw  # first reading after a start applies at once
            return raw
        if raw != rt.occ_settled:
            delay = room.occ_present_delay if raw else room.occ_absent_delay
            if rt.occ_raw_since is not None and (now - rt.occ_raw_since) >= timedelta(minutes=delay):
                rt.occ_settled = raw
                self.log(f"Room {'occupied' if raw else 'empty'}" + (f" for {delay} min" if delay else ""), room.name)
        return rt.occ_settled

    async def _evaluate_room(self, room: RoomConfig, now: datetime, away_now: bool) -> None:
        rt = self.runtime[room.id]
        settings = self.data.settings
        use_away_profile = away_now and settings.away_profile in self.data.profiles
        profile = settings.away_profile if use_away_profile else self.data.state.active_profile
        schedule_name = self.data.room_plans.get(room.id, {}).get(profile or "")

        # optional: room occupancy changes the target, the profile or the schedule used for this room
        notes: list[str] = []
        occ_offset = 0.0
        if room.occupancy_enabled and room.occupancy_entity:
            occ_state = self.hass.states.get(room.occupancy_entity)
            present = self._settled_occupancy(room, rt, occupied(occ_state.state if occ_state else None), now)
            if present is not None:
                kind, value = (
                    (room.occ_present_type, room.occ_present_value)
                    if present
                    else (room.occ_absent_type, room.occ_absent_value)
                )
                label = "occupied" if present else "empty"
                if kind == "offset" and value not in (None, ""):
                    occ_offset = float(value)
                    notes.append(f"room {label}: {occ_offset:+g} °C")
                elif kind == "profile" and value in self.data.profiles:
                    schedule_name = self.data.room_plans.get(room.id, {}).get(value)
                    notes.append(f"room {label}: using profile '{value}'")
                elif kind == "schedule" and value in self.data.schedules:
                    schedule_name = value
                    notes.append(f"room {label}: using schedule '{value}'")

        schedule = self.data.schedules.get(schedule_name or "")
        free_weekday = self.data.settings.feature("free_day")["weekday"] if self.free_day else None
        resolved = resolve(schedule, now, free_weekday) if schedule else Resolved(None, False)
        rt.base_target = resolved.target
        offset = occ_offset + (room.adjust if room.adjust_enabled else 0.0)
        adjusted, adjust_notes = adjust(
            resolved.target,
            offset=offset,
            minimum=room.min_temp if room.limits_enabled else None,
            maximum=room.max_temp if room.limits_enabled else None,
        )
        if room.adjust_enabled and room.adjust:
            notes.append(f"room adjustment {room.adjust:+g} °C")
        notes += [n for n in adjust_notes if "adjustment" not in n]  # limits only; offsets are named above
        learned = self._learned_target(
            room, rt, now, schedule, free_weekday, adjusted,
            offset, room.min_temp if room.limits_enabled else None, room.max_temp if room.limits_enabled else None,
        )
        self._plan_next(
            room, rt, now, schedule if self.season_active and not (away_now and not use_away_profile) else None,
            free_weekday, adjusted, offset,
            room.min_temp if room.limits_enabled else None, room.max_temp if room.limits_enabled else None,
        )
        if learned is not None:
            adjusted, learn_text = learned
            notes.append(learn_text)
        rt.adjustments = ", ".join(notes)
        resolved = Resolved(adjusted, resolved.from_block, resolved.block)
        rt.target = resolved.target

        cutoff = self._cutoff_for(room)
        outdoor = self._outdoor(cutoff) if cutoff.enabled else None
        if cutoff.enabled:
            if outdoor is not None:
                rt.cutoff_restored = False
            elif rt.cutoff_restored and not self._starting(now):
                # Nothing could ever end a cutoff from before the start without an outdoor temperature.
                rt.cutoff, rt.cutoff_restored = self._make_cutoff(cutoff), False
            rt.cutoff.update(now, outdoor, resolved.target)
        allowed = rt.cutoff.heating_allowed if cutoff.enabled else True
        limit = None
        if cutoff.enabled:
            reference = cutoff.threshold if cutoff.threshold is not None else resolved.target
            limit = None if reference is None else reference + cutoff.offset
            if rt.cutoff_logged is not None and rt.cutoff_logged != allowed:
                self.log(
                    "Outdoor cutoff: heating "
                    + ("allowed again" if allowed else "switched off")
                    + f" (outdoor {outdoor if outdoor is not None else '?'} °C, limit {limit if limit is not None else '?'} °C)",
                    room.name,
                )
            rt.cutoff_logged = allowed

        if rt.override is not None and not rt.override.active(now):
            self.log("Manual override expired, schedule applies again", room.name)
            rt.override = None
        window_active = await self._track_window(room, rt, now)
        await self._learn_sample(room, rt, now)
        hold = self._hold_for(room.id)
        hold_target = None
        if hold is not None:
            if hold.mode == "fixed":
                hold_target = hold.value
            else:
                boost = self.data.settings.feature("boost")
                basis = resolved.target if resolved.target is not None else float(boost["fallback"])
                hold_target = round(basis + hold.value, 1)
            low, high = self.target_range(room)
            if not low <= hold_target <= high:
                clamped = min(max(hold_target, low), high)
                rt.adjustments = ", ".join(filter(None, [rt.adjustments, f"hold {hold_target:g} °C limited to {clamped:g} °C"]))
                hold_target = clamped
        decision = decide(
            window_open=window_active,
            window_target=room.window_target if room.window_mode == "lower" else None,
            forecast_warm=self.forecast_warm and room.cutoff_scope != CUTOFF_NONE,
            hold_target=hold_target,
            override_active=rt.override is not None,
            season_active=self.season_active,
            away=away_now and not use_away_profile,
            heating_allowed=allowed,
            schedule_target=resolved.target,
            from_block=resolved.from_block,
        )
        decision = self._protect_from_frost(room, rt, now, decision)
        rt.decision = decision
        await self._track_heatup(room, rt, now)
        rt.current_event = None
        key = (str(decision.reason), decision.target, decision.hold)
        if key != rt.logged:
            rt.logged = key
            detail = (
                f"profile '{profile}', schedule '{schedule_name}'{_block_text(resolved.block)}"
                if schedule_name
                else f"profile '{profile}', no schedule assigned"
            )
            if rt.adjustments:
                detail += f"; {rt.adjustments}"
            why = REASON_TEXT.get(decision.reason, str(decision.reason))
            if decision.reason is Reason.HOLD and hold is not None:
                why = f"hold until {hold.until:%H:%M}"
            if decision.reason is Reason.FORECAST:
                why += f": today's maximum {self.forecast_max:g} °C"
            if decision.reason is Reason.FROST:
                why += f": the room is at {rt.frost.reading:g} °C, minimum {settings.feature('frost')['min_temp']:g} °C"
            if self.free_day and decision.reason in (Reason.SCHEDULE, Reason.DEFAULT, Reason.SCHEDULE_OFF):
                detail += "; free day"
            if decision.reason is Reason.OUTDOOR_CUTOFF:
                why += f": outdoor {outdoor if outdoor is not None else '?'} °C is at or above {limit if limit is not None else '?'} °C"
            if decision.hold:
                until = (rt.override.started + timedelta(minutes=rt.override.minutes)) if rt.override else None
                rt.current_event = self.log(
                    f"Holding: manual override until {until:%H:%M}, schedule paused ({detail})" if until else f"Holding ({detail})",
                    room.name,
                )
            elif decision.target is None:
                rt.current_event = self.log(f"Off: {why} ({detail})", room.name)
            else:
                was = f" (was {rt.prev_target:g} °C)" if rt.prev_target is not None and rt.prev_target != decision.target else ""
                rt.current_event = self.log(f"Target {decision.target:g} °C{was}: {why} ({detail})", room.name)
            rt.prev_target = decision.target if decision.target is not None else rt.prev_target
        await self._apply(room, rt, decision)
        await self._fan_room(room, rt, now, away=away_now)

    async def _track_window(self, room: RoomConfig, rt: RoomRuntime, now: datetime) -> bool:
        """Log window changes and return whether the window should act on the thermostat now."""
        if not room.window_enabled or not room.window_sensors:
            rt.window_since = None
            rt.window_open = []
            return False
        states = {e: self.hass.states.get(e) for e in room.window_sensors}
        opened = [e for e, s in states.items() if s is not None and s.state == STATE_ON]
        if not opened and self._starting(now):
            # sensors often report late after a restart: a window that was open stays open until they do
            opened = [
                e for e in rt.window_open
                if (s := states.get(e)) is None or s.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            ]
        rt.window_open = opened
        open_names = [((s := states.get(e)) and s.attributes.get("friendly_name")) or e for e in opened]
        if open_names and rt.window_since is None:
            rt.window_since = now
            rt.window_notified = False
            self.log(f"Window opened ({', '.join(open_names)})", room.name)
        elif not open_names and rt.window_since is not None:
            minutes = int((now - rt.window_since).total_seconds() // 60)
            self.log(f"Window closed after {minutes} min", room.name)
            rt.window_since = None
        if rt.window_since is None:
            return False
        open_for = now - rt.window_since
        if room.window_too_long and not rt.window_notified and open_for >= timedelta(minutes=room.window_too_long):
            rt.window_notified = True
            text, logged = await self.async_texts(
                "window_open_too_long", {"minutes": int(open_for.total_seconds() // 60), "sensors": ", ".join(open_names)}, {}
            )
            # the user asked for this report: an event for the Log tab and the notification, not an integration problem
            self.log(logged, room.name)
            if room.window_notify:
                await self.async_notify(f"Thermoplan: {room.name}", text)
        if room.window_mode == "observe":
            return False
        return open_for >= timedelta(minutes=room.window_open_delay)

    def _cutoff_for(self, room: RoomConfig) -> CutoffSettings:
        if room.cutoff_scope == CUTOFF_NONE:
            return CutoffSettings(enabled=False)
        if room.cutoff_scope == CUTOFF_GLOBAL:
            return self.data.settings.cutoff
        return room.cutoff

    @staticmethod
    def _make_cutoff(settings: CutoffSettings) -> OutdoorCutoff:
        return OutdoorCutoff(
            off_after=timedelta(minutes=settings.off_after_minutes),
            on_after=timedelta(minutes=settings.on_after_minutes),
            offset=settings.offset,
            threshold=settings.threshold,
        )

    def _outdoor(self, cutoff: CutoffSettings) -> float | None:
        """Outdoor sensor first; fall back to the weather entity when it is unusable."""
        if cutoff.outdoor_sensor:
            state = self.hass.states.get(cutoff.outdoor_sensor)
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                try:
                    return float(state.state)
                except ValueError:
                    pass
        if cutoff.weather_entity:
            state = self.hass.states.get(cutoff.weather_entity)
            if state is not None:
                try:
                    return float(state.attributes["temperature"])
                except (KeyError, TypeError, ValueError):
                    pass
        return None
