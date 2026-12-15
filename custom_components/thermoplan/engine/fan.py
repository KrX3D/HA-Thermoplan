"""Room fan (destratification): when it runs and which commands bring it there. No Home Assistant imports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Home Assistant FanEntityFeature bits
SET_SPEED = 1
DIRECTION = 4
PRESET_MODE = 8

DIRECTIONS = ("forward", "reverse")
TRIGGERS = ("season", "heating")


@dataclass(frozen=True)
class FanConfig:
    trigger: str = "season"  # season: whenever the room heats on its plan; heating: while it really heats
    run_on: int = 10  # minutes after heating stops (trigger heating)
    on_minutes: int = 0  # 0 = continuous, else on this long per cycle
    every_minutes: int = 30  # cycle length
    speed: int = 30  # percentage
    preset: str | None = None  # preset mode instead of a percentage
    direction: str | None = None  # forward | reverse | None (not set)
    boost: bool = False  # run continuously at boost_speed while preheating
    boost_speed: int = 60
    use_occupancy: bool = False  # off while the room is empty
    quiet: bool = False
    quiet_start: int = 1320  # minutes of the day; may cross midnight
    quiet_end: int = 420
    low_target_run: bool = False  # also run while the target is below min_target
    min_target: float = 19.0


@dataclass(frozen=True)
class FanInputs:
    season: bool
    away: bool
    window: bool
    room_off: bool
    target: float | None  # the room's current target
    empty: bool  # the room is settled empty (only when its occupancy feature is on)
    preheat: bool
    heating: bool
    minutes_since_heating: float | None  # None = not seen heating since the start
    minute_of_day: int
    clock: int  # local minutes since the epoch; the interval follows the clock


@dataclass(frozen=True)
class FanWanted:
    """``on`` False = off; ``percentage``/``preset``/``direction`` None = leave as it is."""

    on: bool
    reason: str
    percentage: int | None = None
    preset: str | None = None
    direction: str | None = None


def in_quiet(minute: int, start: int, end: int) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def interval_on(clock: int, on_minutes: int, every_minutes: int) -> bool:
    if on_minutes <= 0 or every_minutes <= 0:
        return True
    return clock % every_minutes < on_minutes


def fan_wanted(cfg: FanConfig, inp: FanInputs) -> FanWanted:
    """What the fan should do now; the first matching rule wins."""

    def off(reason: str) -> FanWanted:
        return FanWanted(False, reason)

    def on(reason: str, speed: int, preset: str | None) -> FanWanted:
        return FanWanted(True, reason, speed, preset, cfg.direction)  # the speed is the fallback for a missing preset

    if not inp.season:
        return off("out_of_season")
    if inp.away:
        return off("away")
    if inp.window:
        return off("window")
    if inp.room_off:
        return off("room_off")
    if cfg.use_occupancy and inp.empty:
        return off("empty")
    if cfg.quiet and in_quiet(inp.minute_of_day, cfg.quiet_start, cfg.quiet_end):
        return off("quiet")
    if inp.preheat and cfg.boost:
        return on("preheat", cfg.boost_speed, None)
    if not cfg.low_target_run and inp.target is not None and inp.target < cfg.min_target:
        return off("low_target")
    reason = "season"
    if cfg.trigger == "heating":
        if inp.heating:
            reason = "heating"
        elif inp.minutes_since_heating is not None and inp.minutes_since_heating < cfg.run_on:
            reason = "run_on"
        else:
            return off("idle")
    if cfg.on_minutes > 0:
        if not interval_on(inp.clock, cfg.on_minutes, cfg.every_minutes):
            return off("interval_off")
        reason = "interval_on" if reason == "season" else reason
    return on(reason, cfg.speed, cfg.preset)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fan_commands(wanted: FanWanted, is_on: bool, attrs: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Fan services (``turn_on``, ``turn_off``, ``set_percentage``, ``set_preset_mode``, ``set_direction``) that
    bring a fan in state ``is_on`` with ``attrs`` to ``wanted``; empty when it already is there.

    Only what the fan supports is sent: a preset it does not list falls back to the percentage, a direction is
    only set with the DIRECTION feature, a percentage only with SET_SPEED. A percentage within one step
    (``percentage_step``, at least 1) counts as equal, so the fan's own rounding is no difference.
    """
    if not wanted.on:
        return [("turn_off", {})] if is_on else []
    features = int(_number(attrs.get("supported_features")) or 0)
    preset = wanted.preset if wanted.preset and wanted.preset in (attrs.get("preset_modes") or []) else None
    percentage = wanted.percentage if preset is None and features & SET_SPEED else None
    direction = wanted.direction if wanted.direction in DIRECTIONS and features & DIRECTION else None

    out: list[tuple[str, dict[str, Any]]] = []
    if not is_on:
        data: dict[str, Any] = {}
        if preset is not None:
            data["preset_mode"] = preset
        elif percentage is not None:
            data["percentage"] = percentage
        out.append(("turn_on", data))
    else:
        if preset is not None and attrs.get("preset_mode") != preset:
            out.append(("set_preset_mode", {"preset_mode": preset}))
        elif percentage is not None:
            current = _number(attrs.get("percentage"))
            step = max(_number(attrs.get("percentage_step")) or 1.0, 1.0)
            if current is None or abs(current - percentage) > step:
                out.append(("set_percentage", {"percentage": percentage}))
    if direction is not None and attrs.get("direction") != direction:
        out.append(("set_direction", {"direction": direction}))
    return out


def unsupported(wanted: FanWanted, attrs: dict[str, Any]) -> list[str]:
    """Settings the fan cannot follow (``direction``, ``preset``), for a one-time log line."""
    features = int(_number(attrs.get("supported_features")) or 0)
    missing = []
    if wanted.on and wanted.direction in DIRECTIONS and not features & DIRECTION:
        missing.append("direction")
    if wanted.on and wanted.preset and wanted.preset not in (attrs.get("preset_modes") or []):
        missing.append("preset")
    return missing
