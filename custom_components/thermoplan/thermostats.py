"""Sending targets to the thermostats and detecting manual changes on them."""

from __future__ import annotations

import logging

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, callback
from homeassistant.exceptions import HomeAssistantError

from .engine.decision import Decision, Reason
from .engine.override import DEFAULT_TOLERANCE, Override, is_manual_change
from .model import OFF_HVAC, RoomConfig
from .runtime import COMMAND_GRACE, SEND_TOLERANCE, STARTUP_GRACE, RoomRuntime, local_now
from .runtime import LOGGER as _LOGGER


class ThermostatMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    async def _apply(self, room: RoomConfig, rt: RoomRuntime, decision: Decision) -> None:
        if decision.hold:
            return
        before = (rt.last_sent, rt.sent_off)
        rt.last_sent = decision.target if decision.target is not None else (
            None if room.off_mode == OFF_HVAC else room.off_target)
        rt.sent_off = decision.target is None
        reached = False
        for entity in room.climates:
            reached = await self._apply_one(room, rt, decision, entity) or reached
        if not reached:
            rt.last_sent, rt.sent_off = before  # nothing was sent: keep what the thermostats really have
        rt.take_control = False

    async def _apply_one(self, room: RoomConfig, rt: RoomRuntime, decision: Decision, entity: str) -> bool:
        """Bring one thermostat to the decision; False when it is unavailable."""
        state = self.hass.states.get(entity)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            if entity not in rt.unavailable_logged:
                rt.unavailable_logged.add(entity)
                # right after a start, integrations such as Better Thermostat are often still loading
                starting = self._started_at is not None and local_now() - self._started_at < STARTUP_GRACE
                self.log(
                    f"Thermostat {entity} is unavailable, nothing sent" + (" (still starting up)" if starting else ""),
                    room.name, logging.INFO if starting else logging.WARNING,
                )
            return False
        if entity in rt.unavailable_logged:
            rt.unavailable_logged.discard(entity)
            self.log(f"Thermostat {entity} is available again", room.name)
        current = state.attributes.get("temperature")
        if state.state != STATE_OFF:
            await self._mark_off(room, entity, False)  # it is on again, whoever did that
        try:
            if decision.target is None:
                if room.off_mode == OFF_HVAC:
                    if state.state != STATE_OFF:
                        await self._call("set_hvac_mode", room, entity, hvac_mode="off")
                    await self._mark_off(room, entity, True)  # we want it off, so this off state is ours
                else:
                    await self._ensure_target(room, entity, state.state, current, room.off_target)
            else:
                await self._ensure_target(room, entity, state.state, current, decision.target)
        except HomeAssistantError as err:
            self.log(f"Could not control {entity}: {err}", room.name, logging.WARNING)
        return True

    def _off_by_us(self, room: RoomConfig, entity: str) -> bool:
        off = self.data.state.off_by_us
        return entity in off or (entity == room.climate_entity and room.id in off)  # older versions stored room ids

    def left_off(self, room: RoomConfig, rt: RoomRuntime) -> list[str]:
        """Thermostats that are off although the plan wants a temperature, because something else switched them off.

        Better Thermostat does that when its radiator thermostat reports off, also after its own command.
        Empty while a window is open: then being off is intended.
        """
        if rt.decision is None or rt.decision.hold or rt.decision.target is None:
            return []
        if rt.window_since is not None or self.device_window_open(room):
            return []
        return self._off_not_ours(room)

    def _off_not_ours(self, room: RoomConfig) -> list[str]:
        states = {entity: self.hass.states.get(entity) for entity in room.climates}
        return [e for e, s in states.items() if s is not None and s.state == STATE_OFF and not self._off_by_us(room, e)]

    async def _ensure_target(
        self, room: RoomConfig, entity: str, hvac: str, current: object, target: float
    ) -> None:
        rt = self.runtime[room.id]
        if hvac == STATE_OFF:
            if self._off_by_us(room, entity) or rt.take_control:
                await self._call("set_hvac_mode", room, entity, hvac_mode="heat")
                await self._mark_off(room, entity, False)
            else:
                # Switched off by something else (e.g. Better Thermostat's window handling, or by hand).
                if entity not in rt.off_noted:
                    rt.off_noted.add(entity)
                    self.log(
                        f"Thermostat {entity} is off but was not switched off by Thermoplan (window handling "
                        "of Better Thermostat, or by hand); leaving it alone until it is on again "
                        "or you reset the manual change",
                        room.name,
                    )
                return
        rt.off_noted.discard(entity)
        try:
            if abs(float(current) - target) <= SEND_TOLERANCE:
                return
        except (TypeError, ValueError):
            pass
        await self._call("set_temperature", room, entity, temperature=target)

    async def _mark_off(self, room: RoomConfig, entity: str, ours: bool) -> None:
        """Remember (persistently) whether a thermostat that is off was switched off by us."""
        off = self.data.state.off_by_us
        if ours and entity not in off:
            off.append(entity)
        elif not ours and (entity in off or (entity == room.climate_entity and room.id in off)):
            if entity in off:
                off.remove(entity)
            if entity == room.climate_entity and room.id in off:
                off.remove(room.id)
        else:
            return
        await self._store.async_save(self.data)

    async def _call(self, service: str, room: RoomConfig, entity: str, **data: object) -> None:
        self.runtime[room.id].last_command = local_now()
        current = self.hass.states.get(entity)
        was = (
            f"thermostat was {current.state}, target {current.attributes.get('temperature')}"
            if current is not None
            else "thermostat state unknown"
        )
        multi = f" on {entity}" if len(room.climates) > 1 else ""
        text = f"Sent climate.{service} {data}{multi} ({was})"
        event = self.runtime[room.id].current_event
        if event is not None:  # show it under the decision that caused it
            event["detail"] = f"{event['detail']}; {text}" if event.get("detail") else text
            _LOGGER.info("[%s] %s", room.name, text)
        else:
            self.log(text, room.name)
        await self.hass.services.async_call(
            "climate",
            service,
            {"entity_id": entity, **data},
            blocking=True,
        )

    @callback
    def _climate_changed(self, event: Event) -> None:
        new = event.data["new_state"]
        room = next(
            (r for r in self.rooms.values() if event.data["entity_id"] in r.climates),
            None,
        )
        if room is None or new is None:
            return
        old = event.data.get("old_state")
        if (old is None or old.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)) and new.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self.hass.async_create_task(self.async_evaluate())  # a thermostat came back (e.g. after a restart): apply the target now
            return
        if room.override_minutes <= 0:
            return
        rt = self.runtime[room.id]
        own = rt.last_command is not None and local_now() - rt.last_command < COMMAND_GRACE
        if (
            old is not None and not own and old.state != new.state
            and STATE_UNAVAILABLE not in (old.state, new.state) and STATE_UNKNOWN not in (old.state, new.state)
        ):
            window = ""
            if room.window_sensors:
                window = "; window " + ("open" if rt.window_since is not None else "closed")
            self.log(f"Thermostat changed from {old.state} to {new.state} (not by Thermoplan{window})", room.name)
        if new.state in (STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN):
            return  # window logic or our own off command
        try:
            temp = float(new.attributes.get("temperature"))
        except (TypeError, ValueError):
            return
        if rt.last_command is not None and local_now() - rt.last_command < COMMAND_GRACE:
            if rt.last_sent is not None and abs(temp - rt.last_sent) > DEFAULT_TOLERANCE:
                self.log(
                    f"Thermostat reports {temp:g} °C shortly after our command ({rt.last_sent:g} °C); ignored",
                    room.name,
                )
            return  # the thermostat is still reacting to our own command
        if rt.sent_off:
            if room.off_mode != OFF_HVAC and abs(temp - room.off_target) < 0.01:
                return
            manual = True  # turned on while we had it off
        else:
            manual = is_manual_change(rt.last_sent, temp, DEFAULT_TOLERANCE)
        if manual and rt.decision is not None and (
            rt.decision.reason is Reason.HOLD
            or (rt.decision.reason is Reason.FROST and self._hold_for(room.id) is not None)  # frost raised a low hold
        ):
            self.log(f"Manual change detected ({temp:g} °C on the thermostat); hold cancelled for this room", room.name)
            self.hass.async_create_task(self.async_cancel_holds([room.id]))
            return
        if manual and rt.decision is not None and rt.decision.reason is not Reason.WINDOW:
            rt.override = Override(local_now(), room.override_minutes, new.entity_id)
            self.log(
                f"Manual change detected ({temp:g} °C on the thermostat, expected "
                f"{'off' if rt.sent_off else rt.last_sent}); schedule paused for {room.override_minutes} min",
                room.name,
            )
            rt.sent_off = False
            rt.last_sent = temp
            self.hass.async_create_task(self.async_evaluate())
