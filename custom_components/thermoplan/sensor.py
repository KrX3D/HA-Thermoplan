"""Per-room target with its reason, and today's heating time."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SUBENTRY_ROOM
from .entity import ThermoplanEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    controller = entry.runtime_data
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_ROOM:
            async_add_entities(
                [
                    RoomTargetSensor(controller, subentry.subentry_id, subentry.title),
                    HeatingTimeSensor(controller, subentry.subentry_id, subentry.title),
                ],
                config_subentry_id=subentry.subentry_id,
            )


class RoomTargetSensor(ThermoplanEntity, SensorEntity):
    """Target Thermoplan wants for a room, with the reason as attribute."""

    _attr_translation_key = "room_target"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, controller, room_id: str, title: str) -> None:
        super().__init__(controller, f"{room_id}_target")
        self._room_id = room_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room_id)},
            name=title,
        )

    @property
    def native_value(self) -> float | None:
        rt = self._controller.runtime.get(self._room_id)
        if rt is None or rt.decision is None or rt.decision.hold:
            return None
        return rt.decision.target

    def _hold_attributes(self) -> dict:
        hold = self._controller._hold_for(self._room_id)
        return {
            "hold_until": hold.until.isoformat() if hold else None,
            "hold_text": (f"{hold.value:g} °C" if hold.mode == "fixed" else f"{hold.value:+g} °C") if hold else None,
            "boost_enabled": bool(self._controller.data.settings.feature("boost")["enabled"]),
        }

    def _real_attributes(self) -> dict:
        room = self._controller.rooms.get(self._room_id)
        if room is None or not room.real_enabled or not room.real_entity:
            return {}
        state = self._controller.hass.states.get(room.real_entity)
        if state is None:
            return {"real_entity": room.real_entity}
        return {
            "real_entity": room.real_entity,
            "real_target": state.attributes.get("temperature"),
            "real_current": state.attributes.get("current_temperature"),
            "real_state": state.state,
        }

    def _fan_attributes(self, rt) -> dict:
        room = self._controller.rooms.get(self._room_id)
        if room is None or room.fan is None:
            return {}
        return {"fan_entity": room.fan, "fan": rt.fan_state, "fan_reason": rt.fan_reason,
                "fan_manual_until": rt.fan_manual_until.isoformat() if rt.fan_manual_until else None}

    @staticmethod
    def _iso(when) -> str | None:
        """Naive local engine time as an ISO string with the HA time zone (usable in templates)."""
        return when.replace(tzinfo=dt_util.get_default_time_zone()).isoformat() if when else None

    def _next_attributes(self, rt) -> dict:
        return {
            "next_change": self._iso(rt.next_at),
            "next_target": rt.next_target,
            "preheat_start": self._iso(rt.preheat_start),
            "preheat_minutes": rt.preheat_minutes,
        }

    @property
    def extra_state_attributes(self) -> dict:
        rt = self._controller.runtime.get(self._room_id)
        if rt is None or rt.decision is None:
            return {}
        return {
            "climate_entity": self._controller.rooms[self._room_id].climate_entity,
            "climate_entities": self._controller.rooms[self._room_id].climates,
            "room_temperature": self._controller.room_temperature(self._controller.rooms[self._room_id]),
            "reason": str(rt.decision.reason),
            "schedule_target": rt.target,
            "base_target": rt.base_target,
            "adjustments": rt.adjustments or None,
            "window_open": rt.window_since is not None or self._controller.device_window_open(self._controller.rooms[self._room_id]),
            "thermostats_off": self._controller.left_off(self._controller.rooms[self._room_id], rt) or None,
            "learning": rt.learning,
            "learning_note": rt.learn_note or None,
            **self._next_attributes(rt),
            **self._hold_attributes(),
            **self._real_attributes(),
            **self._fan_attributes(rt),
            "override_until": (
                (rt.override.started + timedelta(minutes=rt.override.minutes)).isoformat()
                if rt.override
                else None
            ),
        }


class HeatingTimeSensor(ThermoplanEntity, SensorEntity):
    """Minutes the room was heated today, from the daily heating statistics.

    ``last_reset`` marks the new day for the long-term statistics. TOTAL_INCREASING would take the small step
    back after a crash (statistics are saved every 10 minutes) for a new day and count those minutes twice.
    """

    _attr_translation_key = "heating_time_today"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0

    def __init__(self, controller, room_id: str, title: str) -> None:
        super().__init__(controller, f"{room_id}_heating_time_today")
        self._room_id = room_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room_id)},
            name=title,
        )

    @property
    def native_value(self) -> float:
        return self._controller.heating_minutes_today(self._room_id)

    @property
    def last_reset(self) -> datetime:
        return dt_util.start_of_local_day()
