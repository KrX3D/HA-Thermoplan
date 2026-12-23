"""Websocket API used by the editor frontend."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.util import dt as dt_util
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN
from .engine.schedule import validate
from .engine.season import valid_month_day
from .model import (
    CUTOFF_GLOBAL,
    CUTOFF_NONE,
    CUTOFF_ROOM,
    OFF_FIXED,
    OFF_HVAC,
    check_settings,
    schedule_from_dict,
    settings_from_dict,
)
from .backup import BackupInvalid, plan_restore
from .schedy_import import ImportFailed, parse_schedy

if TYPE_CHECKING:
    from .controller import Controller

_LOGGER = logging.getLogger(__name__)


def _controller(hass: HomeAssistant) -> Controller | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


def _with_controller(func):
    """Resolve the controller or answer with an error."""

    async def wrapper(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
        controller = _controller(hass)
        if controller is None:
            connection.send_error(msg["id"], "not_loaded", "Thermoplan is not set up")
            return
        await func(hass, connection, msg, controller)

    return wrapper


@callback
def async_register(hass: HomeAssistant) -> None:
    for handler in (ws_get, ws_set_profiles, ws_set_schedule, ws_delete_schedule, ws_set_room_plan, ws_set_settings, ws_set_season, ws_import_schedy, ws_save_room, ws_delete_room, ws_get_log, ws_hold, ws_cancel_hold, ws_get_learning, ws_reset_learning, ws_merge_stats, ws_export, ws_restore):
        websocket_api.async_register_command(hass, handler)


@websocket_api.websocket_command({vol.Required("type"): "thermoplan/get"})
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_get(hass, connection, msg, controller) -> None:
    connection.send_result(msg["id"], controller.snapshot())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "thermoplan/set_profiles",
        vol.Required("profiles"): [str],
        vol.Optional("renames", default={}): {str: str},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_set_profiles(hass, connection, msg, controller) -> None:
    profiles = msg["profiles"]
    if len(set(profiles)) != len(profiles) or not all(p.strip() for p in profiles):
        connection.send_error(msg["id"], "invalid", "Profile names must be unique and not empty")
        return
    await controller.async_set_profiles(profiles, msg["renames"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/set_schedule", vol.Required("schedule"): dict}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_set_schedule(hass, connection, msg, controller) -> None:
    try:
        schedule = schedule_from_dict(msg["schedule"])
    except (KeyError, TypeError, ValueError) as err:
        connection.send_error(msg["id"], "invalid", f"Malformed schedule: {err}")
        return
    if errors := validate(schedule):
        connection.send_error(msg["id"], "invalid", "; ".join(errors))
        return
    await controller.async_set_schedule(schedule)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/delete_schedule", vol.Required("name"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_delete_schedule(hass, connection, msg, controller) -> None:
    await controller.async_delete_schedule(msg["name"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "thermoplan/set_room_plan",
        vol.Required("room_id"): str,
        vol.Required("plan"): {str: str},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_set_room_plan(hass, connection, msg, controller) -> None:
    if msg["room_id"] not in controller.rooms:
        connection.send_error(msg["id"], "not_found", "Unknown room")
        return
    data = controller.data
    if any(p not in data.profiles or s not in data.schedules for p, s in msg["plan"].items()):
        connection.send_error(msg["id"], "invalid", "Unknown profile or schedule")
        return
    await controller.async_set_room_plan(msg["room_id"], msg["plan"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/set_settings", vol.Required("settings"): dict}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_set_settings(hass, connection, msg, controller) -> None:
    try:
        settings = settings_from_dict(msg["settings"])
        check_settings(settings)
    except (KeyError, TypeError, ValueError) as err:
        connection.send_error(msg["id"], "invalid", f"Malformed settings: {err}")
        return
    await controller.async_set_settings(settings)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/set_season", vol.Required("start"): list, vol.Required("end"): list}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_set_season(hass, connection, msg, controller) -> None:
    """Change only the heating season start/end ([month, day]); used by the card's month strip."""
    start, end = msg["start"], msg["end"]
    if not (valid_month_day(start) and valid_month_day(end)) or start == end:
        connection.send_error(msg["id"], "invalid", "start and end must be different [month, day] dates")
        return
    await controller.async_set_season(tuple(start), tuple(end))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "thermoplan/import_schedy",
        vol.Required("yaml"): str,
        vol.Optional("create_rooms", default=True): bool,
        vol.Optional("dry_run", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_import_schedy(hass, connection, msg, controller) -> None:
    dry_run = msg["dry_run"]
    if not dry_run:
        controller.log(f"Schedy import started ({len(msg['yaml'])} characters)")
    try:
        result = await hass.async_add_executor_job(parse_schedy, msg["yaml"])
        report = await controller.async_import(result, msg["create_rooms"], dry_run)
    except ImportFailed as err:
        if not dry_run:
            controller.log(f"Schedy import failed: {err}", level=logging.WARNING)
        connection.send_error(msg["id"], "invalid", str(err))
        return
    except Exception as err:  # noqa: BLE001 - report every failure to the UI instead of a silent hang
        _LOGGER.exception("Schedy import failed")
        controller.log(f"Schedy import failed: {type(err).__name__}: {err}", level=logging.ERROR)
        connection.send_error(msg["id"], "import_failed", f"{type(err).__name__}: {err}")
        return
    if not dry_run:
        controller.log(
            f"Schedy import done: {len(report['profiles'])} profiles, {len(report['schedules'])} schedules, "
            f"{len(report['rooms_created'])} rooms created, {len(report['rooms_matched'])} matched, "
            f"{len(report['warnings'])} warnings"
        )
    connection.send_result(msg["id"], report)


_OPT_STR = vol.Any(None, str)
_MINUTES = vol.All(int, vol.Range(min=0, max=1439))


def _room_checks(data: dict) -> dict:
    """Checks across room fields (the fan's interval and quiet hours)."""
    if data.get("fan_on_minutes") and data["fan_on_minutes"] >= data.get("fan_every_minutes", 30):
        raise vol.Invalid("Fan: the on time must be shorter than the interval (use 0 for continuous)")
    if data.get("fan_quiet_enabled") and data.get("fan_quiet_start", 1320) == data.get("fan_quiet_end", 420):
        raise vol.Invalid("Fan: quiet hours need different start and end times")
    if data.get("fan_enabled") and not data.get("fan_entity"):
        raise vol.Invalid("Fan: choose a fan entity or switch the fan off")
    return data


ROOM_FIELDS = {
    vol.Required("climate_entity"): vol.All(str, vol.Match(r"^climate\.")),
    vol.Optional("off_mode", default=OFF_HVAC): vol.In([OFF_HVAC, OFF_FIXED]),
    vol.Optional("off_target", default=4.5): vol.All(vol.Coerce(float), vol.Range(min=0, max=35)),
    vol.Optional("override_minutes", default=60): vol.All(int, vol.Range(min=0, max=1440)),
    vol.Optional("window_sensors", default=[]): [str],
    vol.Optional("cutoff_scope", default=CUTOFF_GLOBAL): vol.In(
        [CUTOFF_GLOBAL, CUTOFF_ROOM, CUTOFF_NONE]
    ),
    vol.Optional("outdoor_sensor"): _OPT_STR,
    vol.Optional("weather_entity"): _OPT_STR,
    vol.Optional("threshold"): vol.Any(None, vol.Coerce(float)),
    vol.Optional("off_after_minutes", default=30): vol.All(int, vol.Range(min=0)),
    vol.Optional("on_after_minutes", default=10): vol.All(int, vol.Range(min=0)),
    vol.Optional("offset", default=0.0): vol.Coerce(float),
    vol.Optional("adjust_enabled", default=False): bool,
    vol.Optional("adjust", default=0.0): vol.Coerce(float),
    vol.Optional("limits_enabled", default=False): bool,
    vol.Optional("min_temp"): vol.Any(None, vol.Coerce(float)),
    vol.Optional("max_temp"): vol.Any(None, vol.Coerce(float)),
    vol.Optional("occupancy_enabled", default=False): bool,
    vol.Optional("occupancy_entity"): _OPT_STR,
    vol.Optional("occ_present_type", default="none"): vol.In(["none", "offset", "profile", "schedule"]),
    vol.Optional("occ_present_value"): vol.Any(None, int, float, str),
    vol.Optional("occ_absent_type", default="none"): vol.In(["none", "offset", "profile", "schedule"]),
    vol.Optional("occ_absent_value"): vol.Any(None, int, float, str),
    vol.Optional("window_enabled", default=True): bool,
    vol.Optional("window_mode", default="off"): vol.In(["off", "lower", "observe"]),
    vol.Optional("window_target", default=15.0): vol.Coerce(float),
    vol.Optional("window_open_delay", default=0): vol.All(int, vol.Range(min=0)),
    vol.Optional("window_too_long", default=0): vol.All(int, vol.Range(min=0)),
    vol.Optional("window_notify", default=False): bool,
    vol.Optional("real_enabled", default=False): bool,
    vol.Optional("real_entity"): _OPT_STR,
    vol.Optional("learn_enabled", default=True): bool,
    vol.Optional("extra_climates", default=[]): [vol.All(str, vol.Match(r"^climate\."))],
    vol.Optional("temp_sensor_enabled", default=False): bool,
    vol.Optional("temp_sensor"): _OPT_STR,
    vol.Optional("occ_present_delay", default=0): vol.All(int, vol.Range(min=0)),
    vol.Optional("occ_absent_delay", default=0): vol.All(int, vol.Range(min=0)),
    vol.Optional("fan_enabled", default=False): bool,
    vol.Optional("fan_entity"): vol.Any(None, vol.All(str, vol.Match(r"^fan\.[a-z0-9_]+$"))),
    vol.Optional("fan_trigger", default="season"): vol.In(["season", "heating"]),
    vol.Optional("fan_run_on", default=10): vol.All(int, vol.Range(min=0, max=120)),
    vol.Optional("fan_on_minutes", default=0): vol.All(int, vol.Range(min=0, max=239)),
    vol.Optional("fan_every_minutes", default=30): vol.All(int, vol.Range(min=2, max=240)),
    vol.Optional("fan_speed", default=30): vol.All(int, vol.Range(min=1, max=100)),
    vol.Optional("fan_preset"): vol.Any(None, vol.All(str, vol.Length(max=64))),
    vol.Optional("fan_direction"): vol.Any(None, vol.In(["forward", "reverse"])),
    vol.Optional("fan_boost_enabled", default=False): bool,
    vol.Optional("fan_boost_speed", default=60): vol.All(int, vol.Range(min=1, max=100)),
    vol.Optional("fan_occupancy", default=False): bool,
    vol.Optional("fan_quiet_enabled", default=False): bool,
    vol.Optional("fan_quiet_start", default=1320): _MINUTES,
    vol.Optional("fan_quiet_end", default=420): _MINUTES,
    vol.Optional("fan_low_target_run", default=False): bool,
    vol.Optional("fan_min_target", default=19.0): vol.All(vol.Coerce(float), vol.Range(min=5, max=30)),
    vol.Optional("fan_manual_minutes", default=60): vol.All(int, vol.Range(min=0, max=1440)),
}
ROOM_DATA = vol.All(vol.Schema(ROOM_FIELDS), _room_checks)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "thermoplan/save_room",
        vol.Optional("room_id"): str,
        vol.Required("name"): vol.All(str, vol.Length(min=1)),
        vol.Required("data"): ROOM_DATA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_save_room(hass, connection, msg, controller) -> None:
    room_id = msg.get("room_id")
    if room_id and room_id not in controller.entry.subentries:
        connection.send_error(msg["id"], "not_found", "Unknown room")
        return
    fan = msg["data"].get("fan_entity") if msg["data"].get("fan_enabled") else None
    if fan and (other := next((r for r in controller.rooms.values() if r.fan == fan and r.id != room_id), None)):
        connection.send_error(msg["id"], "invalid", f"Fan {fan} is already used by the room {other.name}")
        return
    new_id = await controller.async_save_room(room_id, msg["name"].strip(), dict(msg["data"]))
    connection.send_result(msg["id"], {"room_id": new_id})


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/delete_room", vol.Required("room_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_delete_room(hass, connection, msg, controller) -> None:
    if msg["room_id"] not in controller.entry.subentries:
        connection.send_error(msg["id"], "not_found", "Unknown room")
        return
    await controller.async_delete_room(msg["room_id"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/get_log", vol.Optional("start"): str, vol.Optional("end"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_get_log(hass, connection, msg, controller) -> None:
    def when(key: str):
        value = msg.get(key)
        if not value:
            return None
        parsed = dt_util.parse_datetime(value)
        return dt_util.as_local(parsed) if parsed else None

    connection.send_result(msg["id"], controller.events_between(when("start"), when("end")))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "thermoplan/hold",
        vol.Optional("rooms"): [str],
        vol.Required("mode"): vol.In(["fixed", "offset"]),
        vol.Required("value"): vol.Coerce(float),
        vol.Required("minutes"): vol.All(int, vol.Range(min=1, max=60 * 24 * 14)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_hold(hass, connection, msg, controller) -> None:
    try:
        ids = controller.room_ids(msg.get("rooms"))
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    try:
        controller.check_hold(ids, msg["mode"], msg["value"])
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "invalid_format", str(err))
        return
    await controller.async_hold(ids, msg["mode"], msg["value"], msg["minutes"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "thermoplan/cancel_hold", vol.Optional("rooms"): [str]})
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_cancel_hold(hass, connection, msg, controller) -> None:
    try:
        ids = controller.room_ids(msg.get("rooms"))
    except ValueError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    await controller.async_cancel_holds(ids)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/merge_stats", vol.Required("room_id"): str, vol.Required("days"): {str: vol.Coerce(float)}}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_merge_stats(hass, connection, msg, controller) -> None:
    await controller.async_merge_stats(msg["room_id"], msg["days"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "thermoplan/get_learning"})
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_get_learning(hass, connection, msg, controller) -> None:
    connection.send_result(msg["id"], controller.learning_overview())


@websocket_api.websocket_command({vol.Required("type"): "thermoplan/reset_learning", vol.Optional("room_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_reset_learning(hass, connection, msg, controller) -> None:
    await controller.async_reset_learning(msg.get("room_id"))
    connection.send_result(msg["id"])


# Rooms in an export may carry keys from a newer version; those are dropped instead of failing.
_ROOM_IMPORT = vol.All(vol.Schema(ROOM_FIELDS, extra=vol.REMOVE_EXTRA), _room_checks)


def _validate_room(data: dict) -> dict:
    try:
        return dict(_ROOM_IMPORT(data))
    except vol.Invalid as err:
        raise ValueError(str(err)) from err


@websocket_api.websocket_command(
    {vol.Required("type"): "thermoplan/export", vol.Optional("include_history", default=False): bool}
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_export(hass, connection, msg, controller) -> None:
    history = msg["include_history"]
    controller.log("Configuration exported" + (" with learned data and heating statistics" if history else ""))
    connection.send_result(msg["id"], controller.export(history))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "thermoplan/restore",
        vol.Required("config"): dict,
        vol.Optional("remove_rooms", default=False): bool,
        vol.Optional("dry_run", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_controller
async def ws_restore(hass, connection, msg, controller) -> None:
    try:
        plan = plan_restore(
            msg["config"],
            controller.room_list(),
            controller.data.room_plans,
            msg["remove_rooms"],
            _validate_room,
        )
    except BackupInvalid as err:
        if not msg["dry_run"]:
            controller.log(f"Restore failed: {err}", level=logging.WARNING)
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], await controller.async_restore(plan, msg["dry_run"]))
