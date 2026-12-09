"""Likely cause for a room that does not reach its target (pure, no Home Assistant imports)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

# valve opening attributes of real thermostats: name -> scale (value / scale = 0..1)
# a hint: message key (``exceptions`` in the translations) and its numbers (value, format spec)
Hint = tuple[str, dict[str, tuple[float, str]]]

VALVE_ATTRS = (("level", 1.0), ("valve_position", 100.0), ("pi_heating_demand", 100.0))
VALVE_OPEN = 0.9  # at or above: the valve counts as fully open
SETPOINT_SAME = 0.5  # real setpoint within this of the target: Better Thermostat does not calibrate
WARM_DEVICE = 1.5  # device reading this much above the room: it measures the radiator's heat


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def valve_opening(attrs: Mapping[str, Any]) -> float | None:
    """Valve opening 0..1 from a real thermostat's attributes, None if it reports none."""
    for name, scale in VALVE_ATTRS:
        value = _num(attrs.get(name))
        if value is not None:
            return max(0.0, min(1.0, value / scale))
    return None


def unreached_cause(
    target: float,
    current: float,
    *,
    real: Mapping[str, Any] | None = None,
    bt_valve_control: bool = False,
    room_action: str | None = None,
) -> list[Hint]:
    """Hints why a room stays below its target, most telling first; empty when nothing stands out.

    ``target`` is the room thermostat's setpoint, ``current`` the room temperature, ``real`` the attributes
    of the real thermostat behind Better Thermostat (if any), ``bt_valve_control`` whether Better Thermostat
    drives the real setpoint as a valve actuator (then the setpoint says nothing), ``room_action`` the room
    thermostat's hvac_action.
    """
    hints: list[Hint] = []
    if real is not None:
        valve = valve_opening(real)
        if valve is not None:
            if valve >= VALVE_OPEN:
                hints.append(("cause_valve_full", {"valve": (valve * 100, ".0f")}))
            else:
                hints.append(("cause_valve", {"valve": (valve * 100, ".0f")}))
        setpoint = _num(real.get("temperature"))
        reading = _num(real.get("current_temperature"))
        if setpoint is not None and not bt_valve_control and (valve is None or valve < VALVE_OPEN):
            if abs(setpoint - target) < SETPOINT_SAME:
                hints.append(("cause_setpoint_same", {"setpoint": (setpoint, "g")}))
            elif setpoint < target:
                hints.append(("cause_setpoint_low", {"setpoint": (setpoint, "g")}))
            if reading is not None and reading >= current + WARM_DEVICE and reading >= setpoint - 0.2:
                hints.append(("cause_device_warm", {"reading": (reading, "g")}))
    if not hints and room_action in ("idle", "off"):
        hints.append((f"cause_{room_action}", {}))
    return hints
