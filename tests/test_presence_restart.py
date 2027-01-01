"""Presence rules across a restart or reload (skipped without HA installed)."""

import pytest

pytest.importorskip("homeassistant")

from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.thermoplan.const import DOMAIN  # noqa: E402
from custom_components.thermoplan.model import PresenceRule, StoreData, store_to_dict  # noqa: E402

PROFILES = ["Home", "Away", "Party"]


def _rules(delay=None):
    return [PresenceRule("home", "Home"), PresenceRule("not_home", "Away", delay=delay)]


async def _start(hass, hass_storage, rules, **states) -> MockConfigEntry:
    """Thermoplan with the persons ``states`` (alex="home", ...; None = no such entity yet)."""
    for name, state in states.items():
        if state is not None:
            hass.states.async_set(f"person.{name}", state)
    async_mock_service(hass, "climate", "set_temperature")
    data = StoreData(profiles=list(PROFILES))
    data.state.active_profile = "Home"
    data.settings.person_entities = [f"person.{name}" for name in states]
    data.settings.presence_rules = rules
    hass_storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": store_to_dict(data)}
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _move(hass, name, state) -> None:
    if state is None:
        hass.states.async_remove(f"person.{name}")
    else:
        hass.states.async_set(f"person.{name}", state)
    await hass.async_block_till_done()


async def _after(hass, freezer, minutes) -> None:
    freezer.tick(minutes * 60 + 1)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _restart(hass, entry, freezer=None, minutes=0, **states) -> None:
    """Stop Thermoplan, let time pass and people move, and start it again from its store."""
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for name, state in states.items():
        await _move(hass, name, state)
    if minutes:
        await _after(hass, freezer, minutes)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _profile(entry) -> str:
    return entry.runtime_data.data.state.active_profile


async def test_leaving_while_stopped_applies_the_rule_at_the_start(hass, hass_storage):
    entry = await _start(hass, hass_storage, _rules(), alex="home")
    await _restart(hass, entry, alex="not_home")
    assert _profile(entry) == "Away"
    assert any("noticed at the start" in e["message"] for e in entry.runtime_data.events)
    await entry.runtime_data.async_set_profile("Party")
    await _restart(hass, entry)
    assert _profile(entry) == "Party"  # handled once only


async def test_leaving_while_stopped_still_waits_for_the_delay(hass, hass_storage, freezer):
    entry = await _start(hass, hass_storage, _rules(10), alex="home")
    await _restart(hass, entry, alex="not_home")
    assert _profile(entry) == "Home"
    await _after(hass, freezer, 10)
    assert _profile(entry) == "Away"


async def test_from_state_works_across_a_restart(hass, hass_storage):
    rules = [PresenceRule("not_home", "Away"), PresenceRule("not_home", "Party", from_state="Work")]
    entry = await _start(hass, hass_storage, rules, alex="Work")
    await _restart(hass, entry, alex="not_home")
    assert _profile(entry) == "Party"


@pytest.mark.parametrize("late", ["unknown", "unavailable", None])
async def test_first_state_after_a_start_keeps_a_profile_chosen_by_hand(hass, hass_storage, late):
    entry = await _start(hass, hass_storage, _rules(), alex="home")
    await entry.runtime_data.async_set_profile("Party")
    await _restart(hass, entry, alex=late)
    await _move(hass, "alex", "home")
    assert _profile(entry) == "Party"
    await _move(hass, "alex", "not_home")  # a real change still counts
    assert _profile(entry) == "Away"


@pytest.mark.parametrize("late", ["unknown", None])
async def test_late_person_who_left_while_stopped(hass, hass_storage, late):
    entry = await _start(hass, hass_storage, _rules(), alex="home", anna="not_home")
    await _restart(hass, entry, alex=late, anna=late)
    await _move(hass, "anna", "not_home")
    assert _profile(entry) == "Home"  # alex is not known yet
    await _move(hass, "alex", "not_home")
    assert _profile(entry) == "Away"


async def test_first_state_ever_is_no_change(hass, hass_storage):
    entry = await _start(hass, hass_storage, _rules(), alex=None)
    await _move(hass, "alex", "not_home")
    assert _profile(entry) == "Home"
    await _move(hass, "alex", "home")
    await _move(hass, "alex", "not_home")
    assert _profile(entry) == "Away"


async def test_pending_switch_keeps_its_time_across_restarts(hass, hass_storage, freezer):
    entry = await _start(hass, hass_storage, _rules(10), alex="home")
    await _move(hass, "alex", "not_home")
    await _after(hass, freezer, 4)
    await _restart(hass, entry)
    await _restart(hass, entry, freezer, 2)
    assert _profile(entry) == "Home"
    await _after(hass, freezer, 3)
    assert _profile(entry) == "Home"
    await _after(hass, freezer, 1)  # 10 minutes after leaving
    assert _profile(entry) == "Away"
    assert entry.runtime_data.data.state.presence["pending"] is None


@pytest.mark.parametrize("late", ["not_home", "unknown", None])
async def test_pending_switch_due_while_stopped(hass, hass_storage, freezer, late):
    entry = await _start(hass, hass_storage, _rules(10), alex="home")
    await _move(hass, "alex", "not_home")
    await _restart(hass, entry, freezer, 15, alex=late)
    if late != "not_home":
        assert _profile(entry) == "Home"
        await _move(hass, "alex", "not_home")
    assert _profile(entry) == "Away"


async def test_pending_switch_is_dropped_when_back_home_after_the_restart(hass, hass_storage, freezer):
    entry = await _start(hass, hass_storage, _rules(10), alex="home")
    await _move(hass, "alex", "not_home")
    await _restart(hass, entry, alex="home")
    await _after(hass, freezer, 15)
    assert _profile(entry) == "Home"


async def test_pending_switch_follows_changed_rules_and_persons(hass, hass_storage, freezer):
    entry = await _start(hass, hass_storage, _rules(10), alex="home", anna="not_home")
    await _move(hass, "alex", "not_home")
    await entry.runtime_data.async_set_profiles(["Home", "Gone", "Party"], {"Away": "Gone"})  # reloads
    await hass.async_block_till_done()
    settings = entry.runtime_data.data.settings
    assert entry.runtime_data._presence_cancel is not None
    await _after(hass, freezer, 10)
    assert _profile(entry) == "Gone"

    await _move(hass, "alex", "home")
    await _move(hass, "alex", "not_home")
    settings.person_entities = ["person.anna"]  # another household: nothing to compare with
    await entry.runtime_data.async_set_settings(settings)
    await hass.async_block_till_done()
    await _after(hass, freezer, 15)
    assert _profile(entry) == "Home"


async def test_unreadable_stored_presence_does_not_block_the_start(hass, hass_storage):
    entry = await _start(hass, hass_storage, _rules(10), alex="home")
    for stored in (None, [], {"persons": 1, "state": 2},
                   {"persons": ["person.alex"], "state": "home", "pending": {"from": "x", "since": 5}}):
        await hass.config_entries.async_unload(entry.entry_id)
        hass_storage[DOMAIN]["data"]["state"]["presence"] = stored
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert _profile(entry) == "Home"


async def test_diagnostics_hides_the_stored_household(hass, hass_storage):
    from custom_components.thermoplan.diagnostics import async_get_config_entry_diagnostics

    rules = [PresenceRule("not_home", "Away", delay=10)]
    entry = await _start(hass, hass_storage, rules, alex="Secret Place")
    await _move(hass, "alex", "not_home")
    await _restart(hass, entry)
    assert dt_util.parse_datetime(entry.runtime_data.data.state.presence["pending"]["since"])
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["state"]["presence"]["state"] == "not_home"
    assert "Secret Place" not in str(diag) and "person.alex" not in str(diag)


async def test_removed_profile_takes_its_rules_along(hass, hass_storage, freezer):
    rules = [*_rules(10), PresenceRule("Work Alex", "Away", from_state="Gym Alex")]
    entry = await _start(hass, hass_storage, rules, alex="home")
    await _move(hass, "alex", "not_home")  # the switch to Away is waiting
    await entry.runtime_data.async_set_profiles(["Party", "Home"])  # reloads
    await hass.async_block_till_done()
    controller = entry.runtime_data
    assert controller.data.settings.presence_rules == [PresenceRule("home", "Home")]
    await _after(hass, freezer, 15)
    assert _profile(entry) == "Home"  # not the first profile of the list
    messages = [event["message"] for event in controller.events]
    assert "Presence rule from any state to 'not_home' removed: its profile 'Away' no longer exists" in messages
    assert "Presence rule from 'Gym Alex' to 'Work Alex' removed: its profile 'Away' no longer exists" in messages
