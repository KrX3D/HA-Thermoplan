"""Likely cause for a room that does not reach its target (pure, no Home Assistant imports)."""

from __future__ import annotations

import json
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


# Better Thermostat asks for heat, but the real thermostat does not follow (e.g. a calibration that
# sets a valve position the TRV cannot take from Home Assistant)
BT_DEMAND = 80.0  # valve % Better Thermostat asks for, at or above: it really wants heat
TRV_FOLLOWS_VALVE = 0.6  # valve opening at or above: the TRV follows
TRV_FOLLOWS_SETPOINT = 1.0  # TRV setpoint this much above its own reading: its regulator opens


def bt_demand(bt: Mapping[str, Any], trv: str, room_temperature: float | None) -> float | None:
    """Valve % Better Thermostat asks of ``trv``, None if it does not say.

    From ``calibration_balance`` (``{trv: {"valve%": N}}``, a dict or JSON string). When Better Thermostat
    does not list the TRV at all (older versions): 100 while it reports heating and its target is at least
    1 °C above the room. When it lists the TRV without a valve % it is unknown.
    """
    listed = False
    for attr in ("calibration_balance", "calibrator_health"):
        value = bt.get(attr)
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                value = None
        if isinstance(value, dict) and trv in value:
            listed = True
            if attr == "calibration_balance" and isinstance(value[trv], dict):
                demand = _num(value[trv].get("valve%"))
                if demand is not None:
                    return demand
    if listed:
        return None  # Better Thermostat controls the TRV but does not say how much: its own regulation decides
    target = _num(bt.get("temperature"))
    if (
        bt.get("hvac_action") == "heating" and target is not None
        and room_temperature is not None and target >= room_temperature + 1.0
    ):
        return 100.0
    return None


def trv_follows(real: Mapping[str, Any]) -> bool:
    """The real thermostat heats: its valve is open, its setpoint is above its own reading, or (without a
    reported valve) it says it is heating."""
    valve = valve_opening(real)
    if valve is not None and valve >= TRV_FOLLOWS_VALVE:
        return True
    setpoint, reading = _num(real.get("temperature")), _num(real.get("current_temperature"))
    if setpoint is not None and reading is not None and setpoint >= reading + TRV_FOLLOWS_SETPOINT:
        return True
    return valve is None and real.get("hvac_action") == "heating"


def bt_not_followed(bt: Mapping[str, Any], trv: str, real: Mapping[str, Any], room_temperature: float | None) -> float | None:
    """The valve % Better Thermostat asks for when it is at least BT_DEMAND and the TRV does not follow, else None."""
    demand = bt_demand(bt, trv, room_temperature)
    if demand is None or demand < BT_DEMAND or trv_follows(real):
        return None
    return demand
