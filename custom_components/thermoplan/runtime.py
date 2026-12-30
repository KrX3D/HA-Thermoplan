"""Runtime state and constants shared by the controller and its parts."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .engine import learning as learn
from .engine.accuracy import HeatUp
from .engine.cutoff import OutdoorCutoff
from .engine.decision import Decision
from .engine.frost import FrostGuard
from .engine.override import Override
from .engine.schedule import Schedule

# Every controller module logs under the controller's name, so existing logger settings keep working.
LOGGER = logging.getLogger(f"{__package__}.controller")

SEND_TOLERANCE = 0.3
# Thermostat updates this soon after our own command are not manual changes.
COMMAND_GRACE = timedelta(seconds=45)
STARTUP_GRACE = timedelta(minutes=5)  # unavailable thermostats are expected this long after a start
# Learning ignores the data this long after a start or after a thermostat was unavailable: Better
# Thermostat parks the valves (5.5 °C) while it starts, so the room does not heat as it normally would.
LEARN_SETTLE = timedelta(minutes=15)
MISSING_PREFIX = "missing_"  # repair issue ids for configured entities that no longer exist
LOG_MAX_EVENTS = 30000  # a hard limit besides the age (30 days at most)
EVAL_INTERVAL = timedelta(minutes=1)


@dataclass
class Hold:
    """A temporary fixed target (or offset) for some rooms; ``rooms`` None means every room."""

    rooms: list[str] | None
    mode: str  # "fixed" or "offset"
    value: float
    started: datetime
    until: datetime

    def covers(self, room_id: str) -> bool:
        return self.rooms is None or room_id in self.rooms

    def to_dict(self) -> dict:
        return {"rooms": self.rooms, "mode": self.mode, "value": self.value,
                "started": self.started.isoformat(), "until": self.until.isoformat()}

    @classmethod
    def from_dict(cls, raw: dict) -> Hold:
        return cls(raw.get("rooms"), raw["mode"], float(raw["value"]),
                   datetime.fromisoformat(raw["started"]), datetime.fromisoformat(raw["until"]))


@dataclass
class RoomRuntime:
    """Mutable per-room state; only the parts in room_state.py survive a restart."""

    cutoff: OutdoorCutoff
    last_sent: float | None = None
    sent_off: bool = False
    override: Override | None = None
    last_command: datetime | None = None
    decision: Decision | None = None
    target: float | None = None
    logged: tuple | None = None  # last (reason, target) written to the log
    prev_target: float | None = None  # target before the last logged change
    take_control: bool = False  # switch the thermostat on even if someone else turned it off
    current_event: dict | None = None  # decision event of this evaluation; commands attach to it
    off_noted: set = field(default_factory=set)
    cutoff_logged: bool | None = None
    cutoff_restored: bool = False  # the cutoff state is from before the start and no outdoor reading came yet
    base_target: float | None = None  # scheduled target before adjustments
    adjustments: str = ""
    window_since: datetime | None = None
    window_notified: bool = False
    window_open: list[str] = field(default_factory=list)  # the sensors that reported it open
    learning: str | None = None  # "preheat" or "coast" while the learned model changes the target
    learn_note: str = ""
    learn_state: dict | None = None
    learn_schedule: Schedule | None = None  # the schedule learn_state was decided with
    heatup: HeatUp | None = None  # the preheating whose result is not known yet
    next_at: datetime | None = None  # next schedule switch of the schedule in use (within 24 h)
    next_target: float | None = None  # target after that switch (adjusted); None = off
    preheat_start: datetime | None = None  # when preheating started or is expected to start
    preheat_minutes: float | None = None  # learned minutes needed to reach the next target; None if out of reach
    unavail_since: datetime | None = None
    unavailable_logged: set = field(default_factory=set)
    device_window: bool = False
    stat_at: datetime | None = None
    stat_heating: bool = False
    off_noted_set: bool = False
    occ_raw: bool | None = None
    occ_raw_since: datetime | None = None
    occ_settled: bool | None = None
    unreach_since: datetime | None = None
    left_off_since: datetime | None = None  # too cold with a thermostat that something else switched off since
    mismatch_since: datetime | None = None
    bt_no_effect_since: datetime | None = None  # Better Thermostat asks for heat the real thermostat does not give since
    bt_no_effect: tuple | None = None  # (valve % asked for, real thermostat attributes) while it lasts
    battery_since: datetime | None = None  # a low battery is reported since
    real_unavail_since: datetime | None = None  # the optional real thermostat is unavailable since
    tracker: learn.SegmentTracker = field(default_factory=learn.SegmentTracker)
    learn_settle_until: datetime | None = None  # a thermostat came back; learning waits until then
    learn_paused: str | None = None  # why learning ignores the data right now (logged on change)
    fan_state: str | None = None  # on | off | manual | unavailable (None = no fan)
    fan_reason: str | None = None  # why, see engine.fan.fan_wanted
    fan_sent: Any = None  # engine.fan.FanWanted Thermoplan last brought the fan to
    fan_sent_at: datetime | None = None
    fan_manual_until: datetime | None = None  # changed by hand: left alone until then
    fan_heat_last: datetime | None = None  # the room was last seen heating (run-on time)
    fan_unavail_since: datetime | None = None
    fan_noted: set = field(default_factory=set)  # (entity, setting) the fan cannot follow, logged once
    fan_error: str | None = None  # last service error, logged once
    frost: FrostGuard = field(default_factory=FrostGuard)
    frost_blind_since: datetime | None = None  # frost protection has no reading of the room since




def local_now() -> datetime:
    """Naive local time, as used by the engine."""
    return dt_util.now().replace(tzinfo=None)
