"""Low battery detection from thermostat attributes and battery entities (no HA imports).

Integrations report batteries in many shapes: a percentage (`battery`, `battery_level`), a voltage
(`voltage`, `battery_voltage`, Homematic reports e.g. 2.1 for 2 x AA), a text (`battery: "Low"`) or a
flag (`low_battery`, `lowbat`). Each function returns a short reading such as ``"15 %"``, ``"2.1 V"`` or
``"low"`` when the battery is low, else ``None``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

MAX_BATTERY_VOLTAGE = 5.0  # above this a voltage is not a thermostat battery (e.g. mains)
LOW_TEXTS = {"low", "critical", "empty", "replace"}
FLAG_ATTRS = ("low_battery", "battery_low", "lowbat", "low_bat", "battery_warning")
PERCENT_ATTRS = ("battery", "battery_level", "battery_percent")
VOLTAGE_ATTRS = ("battery_voltage", "voltage")


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt(value: float) -> str:
    return f"{value:g}"


def low_percent(value: Any, threshold: float) -> str | None:
    """A battery level: a number in percent, or a text such as "Low"."""
    number = _number(value)
    if number is not None:
        return f"{_fmt(number)} %" if 0 <= number <= threshold else None
    if isinstance(value, str) and value.strip().lower() in LOW_TEXTS:
        return "low"
    return None


def low_voltage(value: Any, threshold: float) -> str | None:
    """A battery voltage in volt; values above MAX_BATTERY_VOLTAGE or at 0 (no reading) are ignored."""
    number = _number(value)
    if number is None or not 0 < number < MAX_BATTERY_VOLTAGE:
        return None
    return f"{_fmt(number)} V" if number <= threshold else None


def low_flag(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "on", "yes", "1", *LOW_TEXTS)
    return value is True or (isinstance(value, (int, float)) and value == 1)


def low_from_attributes(attrs: Mapping[str, Any], percent: float, voltage: float) -> str | None:
    """Low battery reported in the attributes of a thermostat entity."""
    for key in FLAG_ATTRS:
        if key in attrs and low_flag(attrs[key]):
            return "low"
    for key in PERCENT_ATTRS:
        if key in attrs and (reading := low_percent(attrs[key], percent)):
            return reading
    for key in VOLTAGE_ATTRS:
        if key in attrs and (reading := low_voltage(attrs[key], voltage)):
            return reading
    return None


def low_from_entity(
    domain: str, device_class: str | None, state: str, unit: str | None, percent: float, voltage: float
) -> str | None:
    """Low battery reported by a battery entity of the thermostat's device.

    ``binary_sensor`` with device class battery: ``on`` means low. ``sensor`` with device class battery:
    percent. ``sensor`` with device class voltage in V: battery voltage.
    """
    if domain == "binary_sensor" and device_class == "battery":
        return "low" if state == "on" else None
    if domain != "sensor":
        return None
    if device_class == "battery":
        return low_percent(state, percent)
    if device_class == "voltage" and (unit or "V") == "V":
        return low_voltage(state, voltage)
    return None
