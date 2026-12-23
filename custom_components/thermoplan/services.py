"""Services for automations and scripts."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN

_ROOMS = {vol.Optional("rooms"): vol.All(cv.ensure_list, [cv.string])}
HOLD_SCHEMA = vol.Schema(
    {
        **_ROOMS,
        vol.Optional("temperature"): vol.Coerce(float),
        vol.Optional("offset"): vol.Coerce(float),
        vol.Optional("minutes", default=60): vol.All(vol.Coerce(int), vol.Range(min=1, max=60 * 24 * 14)),
    }
)
BOOST_SCHEMA = vol.Schema(
    {
        **_ROOMS,
        vol.Optional("offset"): vol.Coerce(float),
        vol.Optional("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1, max=60 * 24 * 14)),
    }
)


def _controller(hass: HomeAssistant):
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Thermoplan is not set up")
    return entries[0].runtime_data


async def _check_user(hass: HomeAssistant, call: ServiceCall, controller, room_ids: list[str] | None = None) -> None:
    """The calling user must be allowed to control the rooms' thermostats (None = all rooms).

    Automations and scripts started by a trigger have no user and are always allowed.
    """
    if not call.context.user_id:
        return
    user = await hass.auth.async_get_user(call.context.user_id)
    if user is None:
        raise UnknownUser(context=call.context, permission=POLICY_CONTROL)
    for room_id in controller.rooms if room_ids is None else room_ids:
        for entity in controller.rooms[room_id].climates:
            if not user.permissions.check_entity(entity, POLICY_CONTROL):
                raise Unauthorized(context=call.context, entity_id=entity, permission=POLICY_CONTROL)


def async_register_services(hass: HomeAssistant) -> None:
    """Register the Thermoplan services once."""
    if hass.services.has_service(DOMAIN, "hold"):
        return

    def room_ids(controller, call: ServiceCall):
        try:
            return controller.room_ids(call.data.get("rooms"))
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def set_profile(call: ServiceCall) -> None:
        controller = _controller(hass)
        await _check_user(hass, call, controller)
        if call.data["profile"] not in controller.data.profiles:
            raise ServiceValidationError(f"Unknown profile: {call.data['profile']}")
        await controller.async_set_profile(call.data["profile"], "service call")

    async def hold(call: ServiceCall) -> None:
        controller = _controller(hass)
        if ("temperature" in call.data) == ("offset" in call.data):
            raise ServiceValidationError("Give either temperature or offset")
        mode, value = ("fixed", call.data["temperature"]) if "temperature" in call.data else ("offset", call.data["offset"])
        ids = room_ids(controller, call)
        await _check_user(hass, call, controller, ids)
        controller.check_hold(ids, mode, value)
        await controller.async_hold(ids, mode, value, call.data["minutes"])

    async def boost(call: ServiceCall) -> None:
        controller = _controller(hass)
        defaults = controller.data.settings.feature("boost")
        ids = room_ids(controller, call)
        await _check_user(hass, call, controller, ids)
        offset = float(call.data.get("offset", defaults["offset"]))
        controller.check_hold(ids, "offset", offset)
        await controller.async_hold(ids, "offset", offset, call.data.get("minutes", defaults["minutes"]))

    async def cancel_hold(call: ServiceCall) -> None:
        controller = _controller(hass)
        ids = room_ids(controller, call)
        await _check_user(hass, call, controller, ids)
        await controller.async_cancel_holds(ids)

    async def set_away(call: ServiceCall) -> None:
        controller = _controller(hass)
        await _check_user(hass, call, controller)
        if "until" in call.data:
            await controller.async_set_away_until(call.data["until"])
        else:
            await controller.async_set_away_days(call.data["days"])

    hass.services.async_register(DOMAIN, "set_profile", set_profile, vol.Schema({vol.Required("profile"): cv.string}))
    hass.services.async_register(DOMAIN, "hold", hold, HOLD_SCHEMA)
    hass.services.async_register(DOMAIN, "boost", boost, BOOST_SCHEMA)
    hass.services.async_register(DOMAIN, "cancel_hold", cancel_hold, vol.Schema(_ROOMS))
    hass.services.async_register(
        DOMAIN, "set_away", set_away,
        vol.Schema({vol.Exclusive("days", "away"): vol.All(vol.Coerce(int), vol.Range(min=0, max=365)), vol.Exclusive("until", "away"): cv.date}),
    )
