"""Was the room warm on time? Follows one preheating from its start until the room is warm."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

REACHED_WITHIN = 0.2  # degrees below the target that count as warm (preheating does not start closer than this either)
EARLY_MINUTES = 15  # still on time: preheating starts 5 minutes early on purpose, and the last 0.2 degrees are not waited for
LATE_MINUTES = 10
GIVE_UP = timedelta(hours=2)  # after the block started
BLOCKED_FOR = timedelta(minutes=5)  # shorter interruptions do not matter (the real thermostat follows with a delay)
MAX_HEATUPS = 20  # results kept per room

ON_TIME, EARLY, LATE, MISSED = "on_time", "early", "late", "missed"


def _minutes(delta: timedelta) -> int:
    return round(delta.total_seconds() / 60)


@dataclass
class HeatUp:
    """A running preheating; ``update`` ends it with a result (a dict for the store) or drops it."""

    start: datetime
    due: datetime  # start of the warmer block
    target: float
    planned: float  # minutes the model expected
    t_start: float
    t_out: float | None = None
    temp: float | None = None  # last known room temperature
    blocked_since: datetime | None = None
    dropped: str | None = None  # why it says nothing about the model

    def update(self, now: datetime, temp: float | None, blocked: str | None = None) -> dict | None:
        """``blocked``: why the room is not heated to the target right now."""
        if temp is not None:
            self.temp = temp
            if round(self.target - temp, 2) <= REACHED_WITHIN:
                return self._result(now)
        if blocked is None:
            self.blocked_since = None
        else:
            self.blocked_since = self.blocked_since or now
            if now - self.blocked_since >= BLOCKED_FOR:
                return self.end(self.blocked_since, blocked)
        return self._result(None) if now >= self.due + GIVE_UP else None

    def end(self, at: datetime, why: str) -> dict | None:
        """Heating to the target ended before the room was warm: a miss if it was late already, else no result."""
        if at > self.due + timedelta(minutes=LATE_MINUTES):
            return self._result(None)
        self.dropped = why
        return None

    def _result(self, reached: datetime | None) -> dict:
        return {
            "start": self.start.isoformat(timespec="seconds"),
            "due": self.due.isoformat(timespec="seconds"),
            "reached": None if reached is None else reached.isoformat(timespec="seconds"),
            "target": self.target,
            "t_start": self.t_start,
            "t_end": self.t_start if self.temp is None else self.temp,
            "t_out": self.t_out,
            "planned": round(self.planned),
        }


def judge(record: dict) -> dict:
    """The stored result plus ``result``, ``actual`` and ``offset`` (minutes after the block start) and ``left``.

    ``left`` is only set when preheating started too late for the planned time (e.g. "Longest
    preheating", or the profile was switched shortly before), so being late is not the model's fault.
    """
    start, due = datetime.fromisoformat(record["start"]), datetime.fromisoformat(record["due"])
    left = _minutes(due - start)
    out = {**record, "actual": None, "offset": None, "left": left if left < record["planned"] else None}
    if record["reached"] is None:
        return {**out, "result": MISSED}
    reached = datetime.fromisoformat(record["reached"])
    offset = _minutes(reached - due)
    result = EARLY if offset < -EARLY_MINUTES else LATE if offset > LATE_MINUTES else ON_TIME
    return {**out, "actual": _minutes(reached - start), "offset": offset, "result": result}
