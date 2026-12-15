"""The optional room fan: run it in the heating season to move the warm air down, leave manual use alone."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError

from .engine.fan import FanConfig, FanInputs, FanWanted, fan_commands, fan_wanted, unsupported
from .model import RoomConfig
from .runtime import RoomRuntime

# Fan updates this soon after our own command are the fan catching up, not a manual change.
FAN_GRACE = timedelta(seconds=60)


def fan_config(room: RoomConfig) -> FanConfig:
    return FanConfig(
        trigger=room.fan_trigger,
        run_on=room.fan_run_on,
        on_minutes=room.fan_on_minutes,
        every_minutes=room.fan_every_minutes,
        speed=room.fan_speed,
        preset=room.fan_preset,
        direction=room.fan_direction,
        boost=room.fan_boost_enabled,
        boost_speed=room.fan_boost_speed,
        use_occupancy=room.fan_occupancy and room.occupancy_enabled,
        quiet=room.fan_quiet_enabled,
        quiet_start=room.fan_quiet_start,
        quiet_end=room.fan_quiet_end,
        low_target_run=room.fan_low_target_run,
        min_target=room.fan_min_target,
    )


class FanMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime``, ``_store`` and ``log``."""

    def _room_target_now(self, room: RoomConfig, rt: RoomRuntime) -> float | None:
        """The target the room has right now (the thermostat's own setpoint during a manual override)."""
        if rt.decision is None:
            return None
        if not rt.decision.hold:
            return rt.decision.target
        state = self.hass.states.get(room.climate_entity)
        try:
            return float(state.attributes["temperature"]) if state is not None else None
        except (KeyError, TypeError, ValueError):
            return None

    def _fan_window(self, room: RoomConfig, rt: RoomRuntime, now: datetime) -> bool:
        """A window of the room is open (after its delay, in every window mode) or the thermostat reports one."""
        if rt.window_since is not None and now - rt.window_since >= timedelta(minutes=room.window_open_delay):
            return True
        return self.device_window_open(room)

    async def _fan_room(self, room: RoomConfig, rt: RoomRuntime, now: datetime, *, away: bool) -> None:
        """Bring the room's fan to what it should do now (called at the end of each room evaluation)."""
        entity = room.fan
        if entity is None:
            rt.fan_state = rt.fan_reason = None
            return
        heating = self._is_heating(room)
        if heating:
            rt.fan_heat_last = now
        state = self.hass.states.get(entity)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            if rt.fan_unavail_since is None:
                rt.fan_unavail_since = now
                self.log(f"Fan {entity} is unavailable", room.name, logging.WARNING, kind="fan")
            rt.fan_state, rt.fan_reason = "unavailable", "unavailable"
            return
        if rt.fan_unavail_since is not None:
            rt.fan_unavail_since = None
            self.log(f"Fan {entity} is available again", room.name, kind="fan")
        is_on = state.state == STATE_ON
        attrs = dict(state.attributes)
        ours = self.data.state.fan_on_by_us

        # a change Thermoplan did not make: leave the fan alone for a while
        if rt.fan_sent is not None and rt.fan_sent_at is not None and now - rt.fan_sent_at >= FAN_GRACE:
            if fan_commands(rt.fan_sent, is_on, attrs):
                rt.fan_sent = None
                minutes = room.fan_manual_minutes
                rt.fan_manual_until = now + timedelta(minutes=minutes) if minutes else None
                self.log(
                    f"Fan changed by hand ({'on' if is_on else 'off'}"
                    + (f", {attrs['percentage']} %" if is_on and attrs.get("percentage") is not None else "")
                    + (f"); Thermoplan leaves it alone for {minutes} min" if minutes else ")"),
                    room.name, kind="fan",
                )
                await self._fan_mine(entity, False)
        if rt.fan_manual_until is not None:
            if now < rt.fan_manual_until:
                rt.fan_state, rt.fan_reason = "manual", "manual"
                return
            rt.fan_manual_until = None
            self.log("Fan: manual pause over, Thermoplan controls the fan again", room.name, kind="fan")

        since = (now - rt.fan_heat_last).total_seconds() / 60 if rt.fan_heat_last is not None else None
        local = now.hour * 60 + now.minute
        offset = now.utcoffset()
        clock = int((now.timestamp() + (offset.total_seconds() if offset else 0)) // 60)
        empty = room.occupancy_enabled and rt.occ_settled is False
        decision = rt.decision
        wanted = fan_wanted(
            fan_config(room),
            FanInputs(
                season=self.season_active,
                away=away,
                window=self._fan_window(room, rt, now),
                room_off=decision is not None and not decision.hold and decision.target is None,
                target=self._room_target_now(room, rt),
                empty=empty,
                preheat=rt.learning == "preheat",
                heating=heating,
                minutes_since_heating=since,
                minute_of_day=local,
                clock=clock,
            ),
        )
        rt.fan_reason = wanted.reason
        mine = entity in ours
        if not wanted.on and not mine:
            # only a fan Thermoplan turned on is turned off; any other is the user's
            rt.fan_state = "on" if is_on else "off"
            rt.fan_sent = None
            return
        for item in unsupported(wanted, attrs):
            if (entity, item) not in rt.fan_noted:
                rt.fan_noted.add((entity, item))
                self.log(
                    f"Fan {entity} cannot set the {item}"
                    + (f" '{wanted.preset}', using {wanted.percentage} %" if item == "preset" else "; it is left as it is"),
                    room.name, kind="fan",
                )
        commands = fan_commands(wanted, is_on, attrs)
        if commands:
            await self._fan_send(room, rt, entity, wanted, commands, now)
        else:
            rt.fan_sent, rt.fan_sent_at = wanted, rt.fan_sent_at or now
        await self._fan_mine(entity, wanted.on)
        rt.fan_state = "on" if wanted.on else "off"

    async def _fan_send(
        self, room: RoomConfig, rt: RoomRuntime, entity: str, wanted: FanWanted,
        commands: list[tuple[str, dict]], now: datetime,
    ) -> None:
        text = ", ".join(f"fan.{service} {data}" if data else f"fan.{service}" for service, data in commands)
        self.log(f"Fan {'on' if wanted.on else 'off'} ({wanted.reason}): {text}", room.name, kind="fan")
        rt.fan_sent, rt.fan_sent_at = wanted, now
        try:
            for service, data in commands:
                await self.hass.services.async_call("fan", service, {"entity_id": entity, **data}, blocking=True)
            rt.fan_error = None
        except HomeAssistantError as err:
            rt.fan_sent = None  # try again at the next evaluation
            if rt.fan_error != str(err):
                rt.fan_error = str(err)
                self.log(f"Could not control the fan {entity}: {err}", room.name, logging.WARNING, kind="fan")

    async def _fan_mine(self, entity: str, mine: bool) -> None:
        """Remember (persistently) which fans Thermoplan turned on."""
        ours = self.data.state.fan_on_by_us
        if mine == (entity in ours):
            return
        if mine:
            ours.append(entity)
        else:
            ours.remove(entity)
        await self._store.async_save(self.data)

    async def _release_fans(self) -> None:
        """Turn off fans Thermoplan turned on that no room uses any more (feature off, entity changed, room deleted)."""
        used = {room.fan for room in self.rooms.values() if room.fan}
        for entity in [e for e in self.data.state.fan_on_by_us if e not in used]:
            state = self.hass.states.get(entity)
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue  # try again when it is back
            if state.state == STATE_ON:
                self.log(f"Fan {entity} is no longer used by a room; turned off", kind="fan")
                try:
                    await self.hass.services.async_call("fan", "turn_off", {"entity_id": entity}, blocking=True)
                except HomeAssistantError as err:
                    self.log(f"Could not turn off the fan {entity}: {err}", level=logging.WARNING, kind="fan")
                    continue
            await self._fan_mine(entity, False)
