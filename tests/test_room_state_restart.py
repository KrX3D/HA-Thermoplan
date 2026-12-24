"""Manual changes, open windows and the outdoor cutoff across restarts and saves (skipped without HA)."""

from datetime import timedelta

import pytest

pytest.importorskip("homeassistant")

from homeassistant.config_entries import ConfigSubentryData  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.thermoplan.const import DOMAIN  # noqa: E402
from custom_components.thermoplan.controller import local_now  # noqa: E402
from custom_components.thermoplan.engine.decision import Reason  # noqa: E402
from custom_components.thermoplan.engine.schedule import Schedule  # noqa: E402
from custom_components.thermoplan.model import CutoffSettings, StoreData, store_to_dict  # noqa: E402

ROOM = "climate.test_room"
WINDOW = "binary_sensor.window"
OUTDOOR = "sensor.outdoor"
STORE = f"{DOMAIN}.rooms"


class Home:
    """One room at 21 °C with a window sensor and an outdoor cutoff (off after 30 min, on after 10)."""

    def __init__(self, hass, hass_storage, freezer) -> None:
        self.hass, self.storage, self.freezer = hass, hass_storage, freezer

    async def start(self, **room) -> None:
        self.hass.states.async_set(ROOM, "heat", {"temperature": 21})
        self.hass.states.async_set(WINDOW, "off")
        self.hass.states.async_set(OUTDOOR, "5")
        for service in ("set_temperature", "set_hvac_mode"):
            async_mock_service(self.hass, "climate", service)
        data = StoreData(profiles=["Home", "Party"], schedules={"s": Schedule("s", {}, default_target=21.0)})
        data.state.active_profile = "Home"
        data.settings.season_start, data.settings.season_end = (1, 1), (12, 31)
        data.settings.cutoff = CutoffSettings(enabled=True, outdoor_sensor=OUTDOOR)
        self.entry = MockConfigEntry(domain=DOMAIN, data={}, subentries_data=[ConfigSubentryData(
            data={"climate_entity": ROOM, "window_sensors": [WINDOW], "window_open_delay": 10, **room},
            subentry_type="room", title="Test room", unique_id=None,
        )])
        self.room_id = next(iter(self.entry.subentries))
        data.room_plans = {self.room_id: {"Home": "s", "Party": "s"}}
        self.storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": store_to_dict(data)}
        self.entry.add_to_hass(self.hass)
        await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()

    @property
    def controller(self):
        return self.entry.runtime_data

    @property
    def rt(self):
        return self.controller.runtime[self.room_id]

    @property
    def reason(self):
        return self.rt.decision.reason

    async def set(self, entity, state, **attributes) -> None:
        if state is None:
            self.hass.states.async_remove(entity)
        else:
            self.hass.states.async_set(entity, state, attributes)
        await self.hass.async_block_till_done()

    async def after(self, minutes) -> None:
        self.freezer.tick(minutes * 60 + 1)
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()

    async def turn_by_hand(self, temperature=24) -> None:
        await self.after(1)  # past the grace time of our own commands
        await self.set(ROOM, "heat", temperature=temperature)
        assert self.rt.override is not None

    async def restart(self, minutes=0, stored=None, **states) -> None:
        old = self.controller
        await self.hass.config_entries.async_unload(self.entry.entry_id)
        for entity, state in {"window": WINDOW, "outdoor": OUTDOOR}.items():
            if entity in states:
                await self.set(state, states[entity])
        if stored is not None:
            self.storage[STORE]["data"] = stored
        if minutes:
            await self.after(minutes)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        assert self.controller is not old

    async def save_room(self, **changes) -> None:
        old = self.controller
        data = {**self.entry.subentries[self.room_id].data, **changes}
        await old.async_save_room(self.room_id, "Test room", data)
        await self.hass.async_block_till_done()
        assert self.controller is not old  # it was reloaded


@pytest.fixture
def home(hass, hass_storage, freezer):
    freezer.move_to("2026-12-02 12:00:00+00:00")
    return Home(hass, hass_storage, freezer)


async def _save_settings(home) -> None:
    await home.controller.async_set_settings(home.controller.data.settings)
    await home.hass.async_block_till_done()


async def _save_profiles(home) -> None:
    await home.controller.async_set_profiles(["Normal", "Party"], {"Home": "Normal"})
    await home.hass.async_block_till_done()


async def _save_room(home) -> None:
    await home.save_room(window_too_long=90)


@pytest.mark.parametrize("save", [Home.restart, _save_settings, _save_profiles, _save_room])
async def test_all_three_survive(home, save):
    await home.start()
    await home.set(OUTDOOR, "25")
    await home.set(WINDOW, "on")
    await home.turn_by_hand()
    before = home.controller
    started, since, warm = home.rt.override.started, home.rt.window_since, home.rt.cutoff.since
    assert None not in (started, since, warm)
    await save(home)
    assert home.controller is not before
    assert (home.rt.override.started, home.rt.window_since, home.rt.cutoff.since) == (started, since, warm)


async def test_manual_change_ends_at_its_original_time(home):
    await home.start()
    await home.turn_by_hand()
    await home.after(20)
    await home.restart(20)
    assert home.rt.decision.hold and home.rt.last_sent == 24
    await home.after(15)
    assert home.rt.decision.hold
    await home.after(5)
    assert home.rt.override is None and home.rt.decision.target == 21
    await home.restart()
    assert home.rt.override is None


async def test_manual_change_that_expired_while_stopped(home):
    await home.start()
    await home.turn_by_hand()
    await home.restart(61)
    assert home.rt.override is None and home.rt.last_sent == 21


async def test_further_manual_change_after_the_restart_counts(home):
    await home.start()
    await home.turn_by_hand()
    await home.restart(20)
    await home.set(ROOM, "heat", temperature=19)
    assert home.rt.last_sent == 19 and home.rt.override.started > local_now() - timedelta(minutes=1)


@pytest.mark.parametrize("change", [{"override_minutes": 0}, {"climate_entity": "climate.other"}])
async def test_manual_change_that_no_longer_fits_the_room(home, change):
    await home.start()
    await home.set("climate.other", "heat", temperature=21)
    await home.turn_by_hand()
    await home.save_room(**change)
    assert home.rt.override is None


async def test_removed_profile_and_reset_end_a_manual_change(home):
    await home.start()
    await home.turn_by_hand()
    await home.controller.async_set_profiles(["Party"])
    await home.hass.async_block_till_done()
    assert home.controller.data.state.active_profile == "Party" and home.rt.override is None
    await home.set(ROOM, "heat", temperature=21)  # it follows our command
    await home.turn_by_hand(25)
    await home.controller.async_clear_overrides()
    await home.restart()
    assert home.rt.override is None


@pytest.mark.parametrize(("active", "kept"), [("Home", True), ("Party", False)])
async def test_restored_backup_ends_a_manual_change_only_with_another_profile(home, active, kept):
    from custom_components.thermoplan.backup import plan_restore

    await home.start()
    await home.turn_by_hand()
    export = {**home.controller.export(), "active_profile": active}
    plan = plan_restore(export, home.controller.room_list(), home.controller.data.room_plans, False)
    await home.controller.async_restore(plan)
    await home.hass.async_block_till_done()
    assert home.controller.data.state.active_profile == active
    assert (home.rt.override is not None) is kept


async def test_open_window_keeps_its_time_and_report(home):
    await home.start(window_too_long=8)
    await home.set(WINDOW, "on")
    await home.after(6)
    await home.restart(3)
    assert home.rt.window_notified and home.reason is not Reason.WINDOW
    await home.restart(1)
    assert home.reason is Reason.WINDOW
    assert sum("open" in e["message"] and "min" in e["message"] for e in home.controller.events) == 1


@pytest.mark.parametrize("late", ["unknown", "unavailable", None])
async def test_window_sensor_that_reports_late(home, late):
    await home.start()
    await home.set(WINDOW, "on")
    since = home.rt.window_since
    await home.after(10)
    await home.restart(window=late)
    assert home.reason is Reason.WINDOW
    await home.set(WINDOW, "on")
    assert home.rt.window_since == since
    await home.restart(window=late)
    await home.after(5)  # not forever: a dead sensor must not keep the heating off
    assert home.rt.window_since is None and home.reason is Reason.DEFAULT


async def test_window_closed_while_stopped(home):
    await home.start()
    await home.set(WINDOW, "on")
    await home.after(10)
    await home.restart(window="off")
    assert home.rt.window_since is None and home.reason is Reason.DEFAULT


async def test_window_sensor_removed_from_the_room(home):
    await home.start()
    await home.set(WINDOW, "on")
    await home.after(10)
    await home.save_room(window_sensors=[])
    assert home.rt.window_since is None and home.reason is Reason.DEFAULT


async def test_cutoff_stays_off_and_its_timers_go_on(home):
    await home.start()
    await home.set(OUTDOOR, "25")
    await home.after(20)
    await home.restart(5)
    assert home.reason is Reason.DEFAULT
    await home.after(5)
    assert home.reason is Reason.OUTDOOR_CUTOFF
    await home.restart()
    assert home.reason is Reason.OUTDOOR_CUTOFF
    await home.set(OUTDOOR, "5")
    await home.after(6)
    await home.restart()
    assert home.reason is Reason.OUTDOOR_CUTOFF
    await home.after(4)
    assert home.reason is Reason.DEFAULT


async def _cut_off(home) -> None:
    await home.start()
    await home.set(OUTDOOR, "25")
    await home.after(30)
    assert home.reason is Reason.OUTDOOR_CUTOFF


async def test_cutoff_without_outdoor_temperature_after_the_start_is_released(home):
    await _cut_off(home)
    await home.restart(outdoor="unavailable")
    assert home.reason is Reason.OUTDOOR_CUTOFF
    await home.after(5)
    assert home.reason is Reason.DEFAULT


@pytest.mark.parametrize("change", [{"enabled": False}, {"outdoor_sensor": None}])
async def test_cutoff_that_was_switched_off_is_forgotten(home, change):
    await _cut_off(home)
    settings = home.controller.data.settings
    for key, value in change.items():
        setattr(settings.cutoff, key, value)
    await _save_settings(home)
    assert home.reason is Reason.DEFAULT
    await home.restart()
    assert STORE not in home.storage or home.storage[STORE]["data"] == {"rooms": {}}


async def test_saved_without_an_unload(home):
    """Home Assistant does not unload entries when it stops, and may also just crash."""
    await home.start()
    await home.turn_by_hand()
    await home.after(1)
    assert home.storage[STORE]["data"]["rooms"][home.room_id]["override"]["last_sent"] == 24


@pytest.mark.parametrize("bad", [
    None, [], {"override": None, "window": 5, "cutoff": []},
    {"override": {"started": "x", "minutes": 60}, "window": {"since": 1, "sensors": [WINDOW]}, "cutoff": {}},
    {"override": {"started": "2026-12-02T12:00:00+00:00", "minutes": 60}},
])
async def test_unreadable_state_does_not_block_the_start(home, bad):
    await home.start()
    await home.restart(stored={"rooms": {home.room_id: bad}})
    assert home.rt.override is None and home.rt.window_since is None and home.reason is Reason.DEFAULT
    assert any("unreadable stored state" in e["message"] for e in home.controller.events)


async def test_times_in_the_future_are_limited_to_now(home):
    """The clock was set back (or summer time ended)."""
    await home.start()
    later = (local_now() + timedelta(hours=5)).isoformat()
    await home.restart(stored={"rooms": {home.room_id: {"override": {"started": later, "minutes": 60, "last_sent": 24}}}})
    assert home.rt.override.started <= local_now()
