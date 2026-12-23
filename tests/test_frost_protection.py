"""Frost protection against a simulated Home Assistant whose thermostat follows the commands."""

from datetime import timedelta

import pytest

pytest.importorskip("homeassistant")

from homeassistant.core import HomeAssistant  # noqa: E402

from custom_components.thermoplan.engine.decision import Reason  # noqa: E402
from custom_components.thermoplan.engine.override import Override  # noqa: E402
from custom_components.thermoplan.engine.schedule import Schedule  # noqa: E402
from custom_components.thermoplan.runtime import Hold, local_now  # noqa: E402

from test_controller import ROOM, _setup, _store  # noqa: E402


class Home:
    """One room with a thermostat that does what it is told."""

    def __init__(self, hass, freezer):
        self.hass, self.freezer, self.sent = hass, freezer, []

        async def climate(call):
            self.sent.append((call.service, call.data.get("hvac_mode", call.data.get("temperature"))))
            state = hass.states.get(call.data["entity_id"])
            attrs = dict(state.attributes)
            if call.service == "set_temperature":
                attrs["temperature"] = call.data["temperature"]
            hass.states.async_set(state.entity_id, call.data.get("hvac_mode", state.state), attrs)

        hass.services.async_register("climate", "set_temperature", climate)
        hass.services.async_register("climate", "set_hvac_mode", climate)

    async def start(self, hass_storage, *, reading=9.0, mode="heat", in_season=False, plan=None, room=None, frost=None, **features):
        self.hass.states.async_set(ROOM, mode, {"temperature": 18, "current_temperature": reading})
        store = _store(features={"frost": {"enabled": True, **(frost or {})}, **features})
        if not in_season:
            day = local_now().date()
            start, end = day + timedelta(days=40), day + timedelta(days=80)
            store["data"]["settings"].update(season_start=[start.month, start.day], season_end=[end.month, end.day])
        self.controller = (await _setup(self.hass, hass_storage, room, store)).runtime_data
        self.room_id = next(iter(self.controller.rooms))
        self.rt = self.controller.runtime[self.room_id]
        self.notified = []

        async def notify(_title, message):
            self.notified.append(message)

        self.controller.async_notify = notify
        if plan is not None:
            self.controller.data.schedules["p"] = Schedule("p", {}, default_target=plan)
            self.controller.data.room_plans[self.room_id] = {"Home": "p"}
        await self.later(0)
        return self

    async def later(self, minutes, **attrs):
        self.freezer.tick(timedelta(minutes=minutes))
        if attrs:
            self.change(**attrs)
        await self.controller.async_evaluate()
        await self.hass.async_block_till_done()

    def change(self, mode=None, **attrs):
        state = self.hass.states.get(ROOM)
        self.hass.states.async_set(ROOM, mode or state.state, {**state.attributes, **attrs})

    @property
    def now(self):
        state = self.hass.states.get(ROOM)
        return state.state if state.state != "heat" else state.attributes["temperature"]

    @property
    def warning(self):
        return self.controller.warnings.get(f"{self.room_id}:frost", "")


@pytest.fixture
async def home(hass: HomeAssistant, freezer):
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-06-10 03:00:00+00:00")
    return Home(hass, freezer)


async def test_off_by_default(home, hass_storage):
    await home.start(hass_storage, frost={"enabled": False})
    await home.later(60)
    assert home.now == "off" and not home.warning


async def test_heats_a_cold_room_outside_the_season_and_stops_again(home, hass_storage):
    await home.start(hass_storage)
    await home.later(9)
    assert home.now == "off"
    await home.later(1)
    assert home.now == 11.0
    assert home.rt.decision.reason is Reason.FROST
    assert "9 °C" in home.warning and "11 °C" in home.warning
    await home.later(29, current_temperature=12.0)
    assert home.now == 11.0
    await home.later(1)
    assert home.now == "off"
    assert home.rt.decision.reason is Reason.OUTSIDE_SEASON


async def test_heats_while_away_and_when_the_schedule_is_off(home, hass_storage):
    await home.start(hass_storage, in_season=True)  # no schedule: off
    await home.later(10)
    assert home.now == 11.0
    await home.controller.async_set_away_days(5)
    await home.later(40, current_temperature=12.0)
    assert home.now == "off" and home.rt.decision.reason is Reason.AWAY
    await home.later(1, current_temperature=9.0)
    await home.later(10)
    assert home.now == 11.0


async def test_fixed_off_temperature_is_raised_and_restored(home, hass_storage):
    await home.start(hass_storage, room={"off_mode": "fixed", "off_target": 4.5})
    assert home.now == 4.5
    await home.later(10)
    assert home.now == 11.0
    await home.later(30, current_temperature=12.0)
    assert home.now == 4.5


async def test_fixed_off_temperature_above_the_frost_target_is_kept(home, hass_storage):
    await home.start(hass_storage, room={"off_mode": "fixed", "off_target": 12})
    await home.later(10)
    assert home.now == 12.0 and "12 °C" in home.warning


async def test_outside_the_season_a_thermostat_off_by_hand_heats_too(home, hass_storage):
    await home.start(hass_storage, mode="off", room={"off_mode": "fixed", "off_target": 4.5})
    assert home.now == "off"
    await home.later(10)
    assert home.now == 11.0


async def test_low_schedule_is_raised_and_a_warm_one_kept(home, hass_storage):
    await home.start(hass_storage, in_season=True, plan=5.0)
    await home.later(10)
    assert home.now == 11.0
    home.controller.data.schedules["p"] = Schedule("p", {}, default_target=21.0)
    await home.later(1)
    assert home.now == 21.0 and home.rt.decision.reason is Reason.DEFAULT
    assert "21 °C" in home.warning  # still too cold, so still reported


async def test_warm_hold_is_kept_and_a_low_one_raised(home, hass_storage):
    await home.start(hass_storage)
    now = local_now()
    home.controller.holds = [Hold(None, "fixed", 20.0, now, now + timedelta(hours=1))]
    await home.later(10)
    assert home.now == 20.0
    home.controller.holds = [Hold(None, "fixed", 6.0, now, now + timedelta(hours=1))]
    await home.later(1)
    assert home.now == 11.0
    # a manual change now cancels the hold, as it would without frost protection
    home.freezer.tick(timedelta(minutes=2))
    home.change(temperature=16)
    await home.hass.async_block_till_done()
    assert not home.controller.holds


async def test_low_manual_change_is_cleared_and_a_warm_one_kept(home, hass_storage):
    await home.start(hass_storage, in_season=True, plan=18.0)
    home.freezer.tick(timedelta(minutes=2))
    home.change(temperature=5)
    await home.hass.async_block_till_done()
    assert home.rt.override is not None
    await home.later(10)
    assert home.rt.override is None
    assert any("override cleared" in e["message"] for e in home.controller.events)
    await home.later(1)
    assert home.now == 18.0  # the schedule is warm enough

    home.rt.override, home.rt.last_sent = Override(local_now(), 60), 16.0
    home.change(temperature=16)
    await home.later(1)
    assert home.rt.override is not None and home.now == 16


@pytest.mark.parametrize("source", ["sensor", "better_thermostat"])
async def test_open_window_warns_and_heats_once_closed(home, hass, hass_storage, source):
    hass.states.async_set("binary_sensor.w", "on" if source == "sensor" else "off")
    await home.start(hass_storage, room={"window_sensors": ["binary_sensor.w"]})
    if source == "better_thermostat":
        home.change(window_open=True)
    await home.later(10)
    assert home.now == "off" and "window is open" in home.warning
    hass.states.async_set("binary_sensor.w", "off")
    await home.later(1, window_open=False)
    assert home.now == 11.0 and len(home.notified) == 1


async def test_thermostat_off_by_hand_in_a_schedule_is_left_alone(home, hass_storage):
    await home.start(hass_storage, in_season=True, plan=18.0)
    home.change(mode="off")
    await home.later(10)
    assert home.now == "off" and "not switched off by Thermoplan" in home.warning


async def test_unavailable_thermostat_is_named(home, hass, hass_storage):
    hass.states.async_set("sensor.t", "8")
    await home.start(hass_storage, room={"temp_sensor_enabled": True, "temp_sensor": "sensor.t"})
    home.change(mode="unavailable")
    await home.later(0)
    await home.later(10)
    assert "8 °C" in home.warning and "unavailable" in home.warning


async def test_lowest_reading_counts(home, hass, hass_storage):
    hass.states.async_set("sensor.t", "20")
    await home.start(hass_storage, reading=5.0, room={"temp_sensor_enabled": True, "temp_sensor": "sensor.t"})
    await home.later(10)
    assert home.now == 11.0 and "5 °C" in home.warning


async def test_one_notification_per_cold_spell(home, hass_storage):
    await home.start(hass_storage)
    for _ in range(3):
        await home.later(1, current_temperature=9.0)
        await home.later(10)
        assert home.now == 11.0
        await home.later(30, current_temperature=12.0)
        assert home.now == "off" and "last at" in home.warning
    assert len(home.notified) == 1
    await home.later(12 * 60)
    assert not home.warning


async def test_frost_warnings_have_their_own_switches(home, hass_storage):
    await home.start(hass_storage, frost={"notify": False}, warnings={"enabled": False, "notify": True})
    await home.later(10)
    assert home.warning and not home.notified
    assert list(home.controller.warnings) == [f"{home.room_id}:frost"]


async def test_no_reading_is_reported(home, hass_storage):
    await home.start(hass_storage, reading=None, warnings={"enabled": False})
    await home.later(29)
    assert not home.controller.warnings
    await home.later(1)
    assert "no temperature reading for 30 min" in home.controller.warnings[f"{home.room_id}:frost_blind"]
