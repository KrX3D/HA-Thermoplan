"""Controller tests against a simulated Home Assistant (skipped without HA installed)."""

import logging

import pytest

pytest.importorskip("homeassistant")

from homeassistant.config_entries import ConfigSubentryData  # noqa: E402
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
    async_mock_service,
)

from custom_components.thermoplan.const import DOMAIN  # noqa: E402
from custom_components.thermoplan.engine.schedule import Schedule  # noqa: E402
from custom_components.thermoplan.model import StoreData, store_to_dict  # noqa: E402

ROOM = "climate.test_room"


def _store(**kwargs) -> dict:
    data = StoreData(
        profiles=["Home"],
        schedules={"s": Schedule("s", {}, default_target=21.0)},
        room_plans={},
    )
    data.settings.season_start = (1, 1)
    data.settings.season_end = (12, 31)
    for key, value in kwargs.items():
        setattr(data.settings, key, value)
    return {"version": 1, "minor_version": 1, "key": DOMAIN, "data": store_to_dict(data)}


async def _setup(hass, hass_storage, room_data=None, store=None) -> MockConfigEntry:
    hass_storage[DOMAIN] = store or _store()
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        subentries_data=[
            ConfigSubentryData(
                data={"climate_entity": ROOM, **(room_data or {})},
                subentry_type="room",
                title="Test room",
                unique_id=None,
            )
        ],
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_applies_default_target(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    # Assign the schedule now that the room id is known, then re-evaluate.
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    await hass.async_block_till_done()
    assert [c.data["temperature"] for c in calls] == [21.0]


async def test_no_schedule_turns_room_off(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    calls = async_mock_service(hass, "climate", "set_hvac_mode")
    await _setup(hass, hass_storage)
    assert [c.data["hvac_mode"] for c in calls] == ["off"]


async def test_away_until_date_updates_entities(hass, hass_storage):
    from datetime import timedelta

    from homeassistant.helpers import entity_registry as er
    from homeassistant.util import dt as dt_util

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_hvac_mode")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    registry = er.async_get(hass)
    until_id = registry.async_get_entity_id("date", DOMAIN, f"{entry.entry_id}_away_until")
    days_id = registry.async_get_entity_id("number", DOMAIN, f"{entry.entry_id}_away_days")
    away_id = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{entry.entry_id}_away")
    assert until_id and days_id and away_id

    target = (dt_util.now() + timedelta(days=3)).date()
    await hass.services.async_call(
        "date", "set_value", {"entity_id": until_id, "date": target.isoformat()}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(until_id).state == target.isoformat()
    assert hass.states.get(days_id).state in ("3.0", "3")
    assert hass.states.get(away_id).state == "on"

    await hass.services.async_call(
        "number", "set_value", {"entity_id": days_id, "value": 0}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(until_id).state == "unknown"
    assert hass.states.get(away_id).state == "off"


async def test_override_ignores_own_command_and_clears_on_profile_change(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    await hass.async_block_till_done()
    rt = controller.runtime[room_id]

    # The thermostat reports an intermediate value right after our command: not manual.
    hass.states.async_set(ROOM, "heat", {"temperature": 17})
    await hass.async_block_till_done()
    assert rt.override is None

    # Once the grace period is over, a different target is a manual change.
    rt.last_command = local_now() - timedelta(minutes=5)
    hass.states.async_set(ROOM, "heat", {"temperature": 25})
    await hass.async_block_till_done()
    assert rt.override is not None

    # Switching profile clears it.
    await controller.async_set_profile("Home")
    assert rt.override is None


async def test_decisions_are_logged(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    messages = [e["message"] for e in controller.events if e["room"] == "Test room"]
    assert any(m.startswith("Target 21 °C") for m in messages)
    assert any("profile 'Home', schedule 's'" in m for m in messages)
    details = [e.get("detail", "") for e in controller.events if e["room"] == "Test room"]
    assert any("Sent climate.set_temperature" in d and "thermostat was heat, target 15" in d for d in details)


async def test_half_degree_change_is_a_manual_change(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    rt = controller.runtime[room_id]
    assert rt.last_sent == 21.0

    rt.last_command = local_now() - timedelta(minutes=5)
    hass.states.async_set(ROOM, "heat", {"temperature": 20.5})  # one thermostat step down
    await hass.async_block_till_done()
    assert rt.override is not None
    assert any("Manual change detected" in e["message"] for e in controller.events)


async def test_thermostat_switched_off_by_someone_else_is_left_alone(hass, hass_storage):
    """Better Thermostat's window handling turns the thermostat off: Thermoplan must not fight it."""
    hass.states.async_set(ROOM, "heat", {"temperature": 21})
    hvac = async_mock_service(hass, "climate", "set_hvac_mode")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()  # heating as planned
    heat_calls = lambda: [c for c in hvac if c.data["hvac_mode"] == "heat"]  # noqa: E731

    hass.states.async_set(ROOM, "off", {"temperature": 21})  # window opened, switched off by BT
    await controller.async_evaluate()
    await controller.async_evaluate()
    assert not heat_calls()
    assert any("not switched off by Thermoplan" in e["message"] for e in controller.events)

    # An explicit reset takes control back.
    await controller.async_clear_overrides()
    assert len(heat_calls()) == 1


async def test_thermostat_we_switched_off_is_switched_on_again(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 21})
    hvac = async_mock_service(hass, "climate", "set_hvac_mode")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)  # no plan yet: the room is off
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    assert [c.data["hvac_mode"] for c in hvac] == ["off"]
    assert ROOM in controller.data.state.off_by_us

    hass.states.async_set(ROOM, "off", {"temperature": 21})
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    assert [c.data["hvac_mode"] for c in hvac] == ["off", "heat"]
    assert ROOM not in controller.data.state.off_by_us


async def test_presence_rule_ignores_attribute_updates_and_keeps_overrides(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now
    from custom_components.thermoplan.model import PresenceRule

    hass.states.async_set("person.alex", "home", {"latitude": 1.0})
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.data.profiles.append("Away")
    controller.data.settings.person_entities = ["person.alex"]
    controller.data.settings.presence_rules = [PresenceRule("home", "Home")]
    await controller.async_set_settings(controller.data.settings)  # saves and reloads
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    rt = controller.runtime[room_id]
    rt.last_command = local_now() - timedelta(minutes=5)
    hass.states.async_set(ROOM, "heat", {"temperature": 25})  # manual change
    await hass.async_block_till_done()
    assert rt.override is not None

    hass.states.async_set("person.alex", "home", {"latitude": 2.0})  # GPS update, same state
    await hass.async_block_till_done()
    assert rt.override is not None
    assert not any("presence rule" in e["message"] for e in controller.events)


async def _target_after_setup(hass, hass_storage, room_data, states=None):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    for entity, state in (states or {}).items():
        hass.states.async_set(entity, state)
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, room_data)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    await hass.async_block_till_done()
    return controller, calls


async def test_room_adjustment_and_limits(hass, hass_storage):
    _, calls = await _target_after_setup(
        hass, hass_storage, {"adjust_enabled": True, "adjust": 1.0, "limits_enabled": True, "max_temp": 21.5}
    )
    assert calls[-1].data["temperature"] == 21.5  # 21 + 1 = 22, limited to 21.5


async def test_room_adjustment_ignored_when_feature_is_switched_off(hass, hass_storage):
    _, calls = await _target_after_setup(
        hass, hass_storage, {"adjust_enabled": False, "adjust": 3.0, "limits_enabled": False, "max_temp": 18}
    )
    assert calls[-1].data["temperature"] == 21.0


async def test_empty_room_lowers_the_target(hass, hass_storage):
    room = {
        "occupancy_enabled": True, "occupancy_entity": "binary_sensor.motion",
        "occ_present_type": "none", "occ_absent_type": "offset", "occ_absent_value": -2.0,
    }
    controller, calls = await _target_after_setup(hass, hass_storage, room, {"binary_sensor.motion": "off"})
    assert calls[-1].data["temperature"] == 19.0
    assert any("room empty" in e["message"] for e in controller.events)


async def test_window_lower_mode(hass, hass_storage):
    room = {"window_sensors": ["binary_sensor.window"], "window_mode": "lower", "window_target": 17.0}
    _, calls = await _target_after_setup(hass, hass_storage, room, {"binary_sensor.window": "on"})
    assert calls[-1].data["temperature"] == 17.0


async def test_window_feature_switched_off_is_ignored(hass, hass_storage):
    room = {"window_sensors": ["binary_sensor.window"], "window_mode": "lower", "window_enabled": False}
    _, calls = await _target_after_setup(hass, hass_storage, room, {"binary_sensor.window": "on"})
    assert calls[-1].data["temperature"] == 21.0


async def test_window_observe_only_logs(hass, hass_storage):
    room = {"window_sensors": ["binary_sensor.window"], "window_mode": "observe"}
    controller, calls = await _target_after_setup(hass, hass_storage, room, {"binary_sensor.window": "on"})
    assert calls[-1].data["temperature"] == 21.0  # the window does not change the thermostat
    assert any(e["message"].startswith("Window opened") for e in controller.events)


async def test_window_open_too_long_is_no_warning_in_the_ha_log(hass, hass_storage, caplog):
    from datetime import timedelta

    room = {"window_sensors": ["binary_sensor.window"], "window_mode": "observe", "window_too_long": 15}
    controller, _ = await _target_after_setup(hass, hass_storage, room, {"binary_sensor.window": "on"})
    rt = next(iter(controller.runtime.values()))
    rt.window_since -= timedelta(minutes=16)
    caplog.clear()
    await controller.async_evaluate()
    assert any(e["message"].startswith("Window open for 16 min") for e in controller.events)
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING and "Window open" in r.getMessage()]


async def test_free_day_uses_the_chosen_weekday(hass, hass_storage):
    from custom_components.thermoplan.controller import local_now
    from custom_components.thermoplan.engine.schedule import Block

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    hass.states.async_set("binary_sensor.holiday", "on")
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    today = local_now().weekday()
    other = (today + 3) % 7
    controller.data.schedules["s"] = Schedule("s", {today: (Block(0, 1440, 19.0),), other: (Block(0, 1440, 23.0),)}, None)
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.data.settings.features = {
        "holiday": {"enabled": True, "entity": "binary_sensor.holiday"},
        "free_day": {"weekday": other},
    }
    await controller.async_evaluate()
    assert controller.free_day and calls[-1].data["temperature"] == 23.0

    controller.data.settings.features["holiday"]["enabled"] = False  # switched off, entity stays
    await controller.async_evaluate()
    assert not controller.free_day and calls[-1].data["temperature"] == 19.0


async def test_calendar_away_and_event_text(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    hass.states.async_set("calendar.vacation", "on", {"message": "Urlaub", "end_time": "2999-01-01 00:00:00"})
    async_mock_service(hass, "climate", "set_hvac_mode")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.data.settings.features = {"calendar_away": {"enabled": True, "entity": "calendar.vacation", "match": "Urlaub"}}
    await controller.async_evaluate()
    assert controller.calendar_away and controller.away_active
    assert controller.runtime[room_id].decision.reason == "away"

    hass.states.async_set("calendar.vacation", "on", {"message": "Frei", "end_time": "2999-01-01 00:00:00"})
    await controller.async_evaluate()
    assert not controller.calendar_away  # another event text does not count as away


async def test_hold_and_boost_and_cancel(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    assert calls[-1].data["temperature"] == 21.0

    await hass.services.async_call(DOMAIN, "boost", {"rooms": ["Test room"], "offset": 2, "minutes": 30}, blocking=True)
    assert calls[-1].data["temperature"] == 23.0
    assert controller.runtime[room_id].decision.reason == "hold"

    await hass.services.async_call(DOMAIN, "hold", {"temperature": 18.5, "minutes": 10}, blocking=True)
    assert calls[-1].data["temperature"] == 18.5  # the newer hold covers every room

    await hass.services.async_call(DOMAIN, "cancel_hold", {}, blocking=True)
    assert calls[-1].data["temperature"] == 21.0
    assert not controller.holds
    assert any("Hold cancelled for all rooms" in e["message"] for e in controller.events)


async def test_hold_expires_and_survives_restart(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import Hold, local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    controller.holds = [Hold(None, "fixed", 25.0, local_now() - timedelta(hours=2), local_now() - timedelta(hours=1))]
    await controller.async_evaluate()
    assert not controller.holds  # expired holds are dropped

    await controller.async_hold(None, "fixed", 24.0, 30)
    assert controller.data.state.holds and controller.data.state.holds[0]["value"] == 24.0


async def test_hold_service_rejects_unknown_room(hass, hass_storage):
    import pytest
    from homeassistant.exceptions import ServiceValidationError

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    await _setup(hass, hass_storage)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "hold", {"rooms": ["Nowhere"], "temperature": 20}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "hold", {"temperature": 20, "offset": 1}, blocking=True)


async def test_hold_rejects_values_outside_safe_and_device_range(hass, hass_storage):
    import pytest
    from homeassistant.exceptions import ServiceValidationError

    hass.states.async_set(ROOM, "heat", {"temperature": 15, "min_temp": 5, "max_temp": 25})
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    for data, key in (
        ({"temperature": 95}, "temperature_out_of_range"),  # typo, above the safe range
        ({"temperature": 26}, "temperature_out_of_range"),  # above the thermostat's max_temp
        ({"temperature": 4.5}, "temperature_out_of_range"),  # below the thermostat's min_temp
        ({"offset": 15}, "offset_out_of_range"),
        ({"offset": "nan"}, "offset_out_of_range"),  # e.g. from a template; compares false with every limit
        ({"offset": "inf"}, "offset_out_of_range"),
        ({"temperature": "nan"}, "temperature_out_of_range"),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(DOMAIN, "hold", {**data, "minutes": 10}, blocking=True)
        assert err.value.translation_key == key
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "boost", {"offset": -11}, blocking=True)
    assert not controller.holds and not calls

    await hass.services.async_call(DOMAIN, "hold", {"temperature": 25, "minutes": 10}, blocking=True)
    assert calls[-1].data["temperature"] == 25


async def test_offset_hold_is_limited_to_device_range(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15, "max_temp": 22})
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await hass.services.async_call(DOMAIN, "boost", {"offset": 3, "minutes": 30}, blocking=True)
    assert calls[-1].data["temperature"] == 22.0  # 21 + 3, limited to max_temp
    assert "limited to 22" in controller.runtime[room_id].adjustments


async def _learning_setup(hass, hass_storage, current, blocks_for_minute):
    import pytest

    from custom_components.thermoplan.controller import local_now
    from custom_components.thermoplan.engine.learning import Model
    from custom_components.thermoplan.engine.schedule import Block, Schedule

    minute = local_now().hour * 60 + local_now().minute
    if minute > 1380:
        pytest.skip("too close to midnight for this timing test")
    hass.states.async_set(ROOM, "heat", {"temperature": 15, "current_temperature": current})
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    today = local_now().weekday()
    controller.data.schedules["s"] = Schedule("s", {today: tuple(Block(*b) for b in blocks_for_minute(minute))}, None)
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.models[room_id] = Model(k=0.002, power=0.06, n_heat=5, n_idle=5)
    controller.data.settings.features = {"learning": {"enabled": True}}
    await controller.async_evaluate()
    return controller, room_id, calls


async def test_preheating_starts_early(hass, hass_storage):
    controller, room_id, calls = await _learning_setup(
        hass, hass_storage, 17.0, lambda m: [(0, m + 30, 18.0), (m + 30, 1440, 21.0)]
    )
    assert calls[-1].data["temperature"] == 21.0  # the 21 °C block is 30 min away, heating up takes longer
    assert controller.runtime[room_id].learning == "preheat"
    assert any(e.get("kind") == "learning" and "Preheating started" in e["message"] for e in controller.events)

    rt = controller.runtime[room_id]
    assert rt.next_target == 21.0 and rt.preheat_start is not None and rt.preheat_start <= rt.next_at
    await hass.async_block_till_done()
    attrs = next(s.attributes for s in hass.states.async_all("sensor") if "next_change" in s.attributes)
    assert attrs["next_target"] == 21.0
    assert attrs["preheat_start"] == rt.preheat_start.replace(tzinfo=dt_util.get_default_time_zone()).isoformat()


async def test_next_switch_and_planned_preheat_are_exposed(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    if local_now().hour * 60 + local_now().minute > 1280:
        pytest.skip("too close to midnight for this timing test")
    controller, room_id, _ = await _learning_setup(
        hass, hass_storage, 17.0, lambda m: [(0, m + 150, 18.0), (m + 150, 1440, 21.0)]
    )
    rt = controller.runtime[room_id]
    assert rt.learning is None  # 150 min away, more than max_lead
    assert rt.next_target == 21.0
    assert rt.next_at - local_now() <= timedelta(minutes=150)
    assert rt.preheat_minutes > 0
    assert rt.next_at - timedelta(minutes=120) <= rt.preheat_start < rt.next_at
    await hass.async_block_till_done()
    attrs = next(s.attributes for s in hass.states.async_all("sensor") if "next_change" in s.attributes)
    assert attrs["next_change"] == rt.next_at.replace(tzinfo=dt_util.get_default_time_zone()).isoformat()
    assert attrs["preheat_minutes"] == rt.preheat_minutes

    controller.data.settings.features["learning"]["enabled"] = False
    await controller.async_evaluate()
    assert rt.preheat_start is None and rt.next_target == 21.0  # the switch is still shown


async def test_next_switch_to_off_has_no_preheat(hass, hass_storage):
    controller, room_id, _ = await _learning_setup(
        hass, hass_storage, 17.0, lambda m: [(0, m + 30, 21.0)]
    )
    rt = controller.runtime[room_id]
    assert rt.next_at is not None and rt.next_target is None and rt.preheat_start is None

async def test_coasting_stops_heating_early(hass, hass_storage):
    controller, room_id, calls = await _learning_setup(
        hass, hass_storage, 22.0, lambda m: [(0, m + 30, 21.0), (m + 30, 1440, 18.0)]
    )
    assert calls[-1].data["temperature"] == 18.0  # the room stays warm enough until the cooler block
    assert controller.runtime[room_id].learning == "coast"


async def test_learning_switched_off_does_nothing(hass, hass_storage):
    controller, room_id, calls = await _learning_setup(
        hass, hass_storage, 17.0, lambda m: [(0, m + 30, 18.0), (m + 30, 1440, 21.0)]
    )
    controller.data.settings.features["learning"]["enabled"] = False
    controller.runtime[room_id].learn_state = None
    await controller.async_evaluate()
    assert controller.runtime[room_id].learning is None
    assert calls[-1].data["temperature"] == 18.0


async def test_warning_when_the_target_is_not_reached_and_it_clears(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    assert not controller.warnings  # only just started

    controller.runtime[room_id].unreach_since = local_now() - timedelta(hours=4)
    await controller.async_evaluate()
    assert f"{room_id}:unreachable" in controller.warnings
    assert any(e.get("kind") == "warning" for e in controller.events)

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 20.8})
    await controller.async_evaluate()
    assert not controller.warnings
    assert any(e["message"].startswith("Resolved") for e in controller.events)


async def test_no_not_reached_warning_while_preheating(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    controller, room_id, _ = await _learning_setup(
        hass, hass_storage, 17.0, lambda m: [(0, m + 30, 18.0), (m + 30, 1440, 21.0)]
    )
    rt = controller.runtime[room_id]
    assert rt.learning == "preheat"  # target 21 °C already, the block starts in 30 min
    rt.unreach_since = local_now() - timedelta(hours=4)
    await controller.async_evaluate()
    assert f"{room_id}:unreachable" not in controller.warnings
    assert rt.unreach_since is None  # the clock starts with the block, not with preheating


async def test_a_warning_is_raised_and_notified_once_when_evaluations_overlap(hass, hass_storage):
    import asyncio
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.data.settings.features["warnings"] = {"enabled": True, "notify": True}
    sent = []

    async def slow_notify(title, message):
        await asyncio.sleep(0.01)  # a real notify service call yields to the event loop
        sent.append(message)

    controller.async_notify = slow_notify
    await controller.async_evaluate()
    controller.runtime[room_id].unreach_since = local_now() - timedelta(hours=4)
    await asyncio.gather(controller.async_evaluate(), controller.async_evaluate())
    assert len(sent) == 1
    assert sum(1 for e in controller.events if e["message"].startswith("Warning:")) == 1


async def test_warnings_can_be_switched_off(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "unavailable")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.runtime[room_id].unavail_since = local_now() - timedelta(hours=2)
    await controller.async_evaluate()
    assert f"{room_id}:unavailable" in controller.warnings
    controller.data.settings.features["warnings"] = {"enabled": False}
    await controller.async_evaluate()
    assert not controller.warnings


async def test_all_thermostats_of_a_room_get_the_target(hass, hass_storage):
    hass.states.async_set("climate.second", "heat", {"temperature": 15})
    controller, calls = await _target_after_setup(hass, hass_storage, {"extra_climates": ["climate.second"]})
    assert {c.data["entity_id"] for c in calls} == {ROOM, "climate.second"}
    assert all(c.data["temperature"] == 21.0 for c in calls)


async def test_external_sensor_gives_the_room_temperature(hass, hass_storage):
    room = {"temp_sensor_enabled": True, "temp_sensor": "sensor.room"}
    controller, _ = await _target_after_setup(hass, hass_storage, room, {"sensor.room": "19.4"})
    assert controller.room_temperature(next(iter(controller.rooms.values()))) == 19.4
    room_cfg = next(iter(controller.rooms.values()))
    room_cfg.temp_sensor_enabled = False
    hass.states.async_set(ROOM, "heat", {"temperature": 15, "current_temperature": 18.0})
    assert controller.room_temperature(room_cfg) == 18.0  # switched off: back to the thermostat's own reading


async def test_empty_room_delay(hass, hass_storage):
    from datetime import timedelta

    room = {
        "occupancy_enabled": True, "occupancy_entity": "binary_sensor.motion",
        "occ_absent_type": "offset", "occ_absent_value": -2.0, "occ_absent_delay": 10,
    }
    controller, calls = await _target_after_setup(hass, hass_storage, room, {"binary_sensor.motion": "on"})
    room_id = next(iter(controller.rooms))
    hass.states.async_set("binary_sensor.motion", "off")
    await hass.async_block_till_done()
    assert calls[-1].data["temperature"] == 21.0  # empty, but not for 10 minutes yet
    controller.runtime[room_id].occ_raw_since -= timedelta(minutes=11)
    await controller.async_evaluate()
    await hass.async_block_till_done()
    assert calls[-1].data["temperature"] == 19.0


async def test_coasting_skipped_for_a_short_dip(hass, hass_storage):
    controller, room_id, calls = await _learning_setup(
        hass, hass_storage, 22.0, lambda m: [(0, m + 30, 21.0), (m + 30, m + 50, 18.0), (m + 50, 1440, 21.0)]
    )
    assert controller.runtime[room_id].learning is None  # the room would be heated again 20 minutes later


async def test_presence_rule_from_state_with_delay(hass, hass_storage):
    from custom_components.thermoplan.model import PresenceRule

    hass.states.async_set("person.alex", "work")
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    controller.data.profiles.append("Away")
    controller.data.profiles.append("Warm")
    controller.data.settings.person_entities = ["person.alex"]
    controller.data.settings.presence_rules = [
        PresenceRule("not_home", "Away"),
        PresenceRule("not_home", "Warm", from_state="work", delay=90),
    ]
    await controller.async_set_settings(controller.data.settings)
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    hass.states.async_set("person.alex", "not_home")
    await hass.async_block_till_done()
    assert any("'Warm' in 90 min" in e["message"] for e in controller.events)
    assert controller.data.state.active_profile != "Away"


async def _household(hass, hass_storage, rules, **states):
    """Controller with the persons ``states`` (alex="home", ...) and the profiles Home and Away."""
    for name, state in states.items():
        if state is not None:
            hass.states.async_set(f"person.{name}", state)
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_hvac_mode")
    store = _store(person_entities=[f"person.{name}" for name in states], presence_rules=rules)
    store["data"]["profiles"] = ["Home", "Away"]
    store["data"]["state"]["active_profile"] = "Home"
    return (await _setup(hass, hass_storage, store=store)).runtime_data


async def _move(hass, name, state) -> None:
    if state is None:
        hass.states.async_remove(f"person.{name}")
    else:
        hass.states.async_set(f"person.{name}", state)
    await hass.async_block_till_done()


async def _after(hass, freezer, minutes) -> None:
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.tick(minutes * 60 + 1)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _rules(delay=None):
    from custom_components.thermoplan.model import PresenceRule

    return [PresenceRule("home", "Home"), PresenceRule("not_home", "Away", delay=delay)]


async def test_household_last_one_gone_first_one_home(hass, hass_storage):
    controller = await _household(hass, hass_storage, _rules(), alex="home", anna="home")
    await _move(hass, "alex", "not_home")
    assert controller.data.state.active_profile == "Home"  # anna is still there
    await _move(hass, "anna", "Work")
    assert controller.data.state.active_profile == "Away"
    await _move(hass, "alex", "home")
    assert controller.data.state.active_profile == "Home"
    await _move(hass, "anna", "home")  # the second one changes nothing
    changes = [e["message"] for e in controller.events if "person." in e["message"]]
    assert len(changes) == 2 and all(m.startswith("Profile changed") for m in changes)


async def test_household_delay_keeps_running_while_people_move_outside(hass, hass_storage, freezer):
    controller = await _household(hass, hass_storage, _rules(10), alex="not_home", anna="home")
    await _move(hass, "anna", "not_home")
    await _after(hass, freezer, 6)
    await _move(hass, "alex", "Shop")
    assert controller.data.state.active_profile == "Home"
    await _after(hass, freezer, 5)  # 11 min after the last one left, 5 after alex moved
    assert controller.data.state.active_profile == "Away"


async def test_household_return_cancels_the_pending_switch(hass, hass_storage, freezer):
    controller = await _household(hass, hass_storage, _rules(10), alex="not_home", anna="home")
    await _move(hass, "anna", "not_home")
    await _move(hass, "alex", "home")
    await _after(hass, freezer, 11)
    assert controller.data.state.active_profile == "Home"


@pytest.mark.parametrize("lost", ["unknown", "unavailable", None])
async def test_household_unknown_person_keeps_the_profile(hass, hass_storage, freezer, lost):
    controller = await _household(hass, hass_storage, _rules(10), alex="not_home", anna="home")
    await _move(hass, "anna", "not_home")
    await _move(hass, "alex", lost)  # cancels the pending switch
    await _after(hass, freezer, 11)
    assert controller.data.state.active_profile == "Home"
    assert any("state of person.alex is not known" in e["message"] for e in controller.events)
    await _move(hass, "anna", lost)
    assert any("state of person.alex, person.anna is not known" in e["message"] for e in controller.events)
    await _move(hass, "anna", "not_home")
    await _move(hass, "alex", "not_home")  # known again: everyone is away
    await _after(hass, freezer, 11)
    assert controller.data.state.active_profile == "Away"


async def test_household_zone_rule_needs_everyone_there(hass, hass_storage):
    from custom_components.thermoplan.model import PresenceRule

    controller = await _household(hass, hass_storage, [PresenceRule("Work", "Away")], alex="home", anna="Work")
    await _move(hass, "alex", "not_home")
    assert controller.data.state.active_profile == "Home"
    await _move(hass, "alex", "Work")
    assert controller.data.state.active_profile == "Away"


async def test_diagnostics_hides_a_household(hass, hass_storage):
    controller = await _household(hass, hass_storage, _rules(10), alex="Work Alex", sam="home")
    await _move(hass, "sam", "Work Alex")  # logs the zone as household state
    await _move(hass, "sam", "not_home")
    controller.log("Profile changed from 'Home' to 'Away' (presence rule: person.sam changed from 'Work Alex' to 'not_home'; "
                   "household changed from 'Work Alex' to 'not_home' (kept for the delay))")
    assert any("household changed from 'home' to 'Work Alex'" in e["message"] for e in controller.events)
    diag = await _diagnostics_without_persons(hass, controller.entry)
    assert any("household changed from '**REDACTED**'" in e["message"] for e in diag["log"])
    assert any(e["message"].startswith("Profile changed from 'Home' to 'Away'") for e in diag["log"])


async def test_delayed_presence_rule_switches_after_the_delay(hass, hass_storage):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.thermoplan.model import PresenceRule

    hass.states.async_set("person.alex", "home")
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    controller.data.profiles.append("Away")
    controller.data.settings.person_entities = ["person.alex"]
    controller.data.settings.presence_rules = [PresenceRule("not_home", "Away", delay=10)]
    await controller.async_set_settings(controller.data.settings)
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    hass.states.async_set("person.alex", "not_home")
    await hass.async_block_till_done()
    assert controller.data.state.active_profile == "Home"  # still waiting
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=11))
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    assert controller.data.state.active_profile == "Away"


async def test_heating_time_is_recorded_and_merged(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "hvac_action": "heating"})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    now = local_now()
    await controller._record_stats(now)
    await controller._record_stats(now + timedelta(minutes=3))
    today = now.date().isoformat()
    assert controller.data.stats[room_id][today] == 3.0

    await controller.async_merge_stats(room_id, {today: 500.0, "2020-01-01": 42.0})
    assert controller.data.stats[room_id][today] == 3.0  # today stays with the live recording
    assert controller.data.stats[room_id]["2020-01-01"] == 42.0
    assert controller.data.stats_seeded


def _heating_time(hass):
    return next(s for s in hass.states.async_all("sensor") if s.attributes.get("device_class") == "duration")


async def test_heating_time_sensor_counts_today_and_restarts_at_midnight(hass, hass_storage, freezer):
    from datetime import datetime, timedelta

    zone = dt_util.get_default_time_zone()
    evening = datetime(2026, 1, 10, 23, 50, tzinfo=zone)
    freezer.move_to(evening)
    hass.states.async_set(ROOM, "heat", {"temperature": 21, "hvac_action": "heating"})
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_hvac_mode")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    state = _heating_time(hass)
    assert float(state.state) == 0
    assert state.attributes["state_class"] == "total"
    assert state.attributes["unit_of_measurement"] == "min"

    freezer.move_to(evening + timedelta(minutes=4))
    await controller.async_evaluate()
    state = _heating_time(hass)
    assert float(state.state) == 4
    assert state.attributes["last_reset"] == datetime(2026, 1, 10, tzinfo=zone).isoformat()

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "hvac_action": "idle"})
    await controller.async_evaluate()
    freezer.move_to(evening + timedelta(minutes=11))
    await controller.async_evaluate()
    state = _heating_time(hass)
    assert float(state.state) == 0
    assert state.attributes["last_reset"] == datetime(2026, 1, 11, tzinfo=zone).isoformat()


@pytest.mark.parametrize("how", ["reload", "stop"])
async def test_heating_time_survives_reload_and_shutdown(hass, hass_storage, freezer, how):
    from datetime import datetime, timedelta

    from homeassistant.const import EVENT_HOMEASSISTANT_STOP

    noon = datetime(2026, 1, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(noon)
    hass.states.async_set(ROOM, "heat", {"temperature": 21, "hvac_action": "heating"})
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_hvac_mode")
    entry = await _setup(hass, hass_storage)
    room_id = next(iter(entry.runtime_data.rooms))
    for minutes in (3, 6):  # the first save is immediate, the next one only 10 minutes later
        freezer.move_to(noon + timedelta(minutes=minutes))
        await entry.runtime_data.async_evaluate()

    if how == "reload":
        await hass.config_entries.async_reload(entry.entry_id)
    else:
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert hass_storage[DOMAIN]["data"]["stats"][room_id] == {"2026-01-10": 6.0}
    assert float(_heating_time(hass).state) == 6


async def test_thermostat_coming_back_is_applied_at_once(hass, hass_storage):
    hass.states.async_set(ROOM, "unavailable")
    calls = async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    assert not calls
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    await hass.async_block_till_done()
    assert calls[-1].data["temperature"] == 21.0


async def test_real_thermostat_valve_counts_as_heating(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 20})
    hass.states.async_set("climate.real", "auto", {"temperature": 21, "current_temperature": 20, "level": 0.5, "valve": 4})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room = next(iter(controller.rooms.values()))
    assert controller._is_heating(room)
    hass.states.async_set("climate.real", "auto", {"temperature": 21, "current_temperature": 20, "level": 0, "valve": 4})  # valve stays 4 on real devices
    assert not controller._is_heating(room)
    assert controller._heating_signal(room) == "idle"


async def test_window_open_reported_by_the_thermostat_pauses_the_mismatch_warning(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 21, "window_open": True})
    hass.states.async_set("climate.real", "heat", {"temperature": 5, "current_temperature": 21})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.runtime[room_id].mismatch_since = local_now() - timedelta(hours=1)
    await controller._check_warnings(local_now())
    assert not any(k.endswith(":mismatch") for k in controller.warnings)
    assert any("reported by the thermostat" in e["message"] for e in controller.events)


async def test_no_mismatch_warning_when_better_thermostat_drives_the_valve(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    # Better Thermostat in optimal/PID control sets the TRV to 6.5 to close its valve
    bt = {"temperature": 19, "current_temperature": 23, "control_mode": "optimal",
          "calibration_balance": '{"climate.real": {"valve%": 0}}'}
    hass.states.async_set(ROOM, "heat", bt)
    hass.states.async_set("climate.real", "heat", {"temperature": 6.5, "current_temperature": 22})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.runtime[room_id].mismatch_since = local_now() - timedelta(hours=1)
    await controller._check_warnings(local_now())
    assert not any(k.endswith(":mismatch") for k in controller.warnings)
    assert controller.runtime[room_id].mismatch_since is None
    # without the valve control attributes the same gap is still a mismatch
    hass.states.async_set(ROOM, "heat", {"temperature": 19, "current_temperature": 23})
    controller.runtime[room_id].mismatch_since = local_now() - timedelta(hours=1)
    await controller._check_warnings(local_now())
    assert any(k.endswith(":mismatch") for k in controller.warnings)


async def test_low_battery_warning(hass, hass_storage):
    from datetime import timedelta

    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    from custom_components.thermoplan.controller import local_now

    # Better Thermostat drives a Homematic IP TRV (voltage attribute) and lists a sensor battery
    bt = {"temperature": 19, "current_temperature": 20, "calibrator_health": {"climate.trv": "healthy"},
          "batteries": '{"sensor.temp": {"battery": "83", "battery_id": "sensor.temp_battery"}}'}
    hass.states.async_set(ROOM, "heat", bt)
    hass.states.async_set("climate.trv", "heat", {"temperature": 11.5, "battery": "High", "voltage": 2.1})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    now = local_now()

    # off by default
    await controller._check_warnings(now)
    assert f"{room_id}:battery" not in controller.warnings

    controller.data.settings.features["warnings"] = {"enabled": True, "battery": True}
    await controller._check_warnings(now)
    assert f"{room_id}:battery" not in controller.warnings  # held for 30 minutes first
    await controller._check_warnings(now + timedelta(minutes=31))
    assert "climate.trv (2.1 V)" in controller.warnings[f"{room_id}:battery"]

    # a battery entity on the thermostat's device is found too
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "trv")})
    reg = er.async_get(hass)
    reg.async_get_or_create("climate", "test", "trv", device_id=dev.id, suggested_object_id="trv_dev")
    reg.async_get_or_create("sensor", "test", "trv_bat", device_id=dev.id, suggested_object_id="trv_battery")
    bt["calibrator_health"] = {"climate.trv_dev": "healthy"}
    hass.states.async_set(ROOM, "heat", bt)
    hass.states.async_set("climate.trv_dev", "heat", {"temperature": 11.5, "voltage": 2.9})
    hass.states.async_set("sensor.trv_battery", "9", {"device_class": "battery", "unit_of_measurement": "%"})
    await controller._check_warnings(now + timedelta(minutes=32))
    text = controller.warnings[f"{room_id}:battery"]
    assert text == "Test room: low battery: sensor.trv_battery (9 %)"

    # resolved when the battery is fine again
    hass.states.async_set("sensor.trv_battery", "100", {"device_class": "battery", "unit_of_measurement": "%"})
    await controller._check_warnings(now + timedelta(minutes=33))
    assert f"{room_id}:battery" not in controller.warnings
    assert controller.runtime[room_id].battery_since is None


async def test_log_survives_a_reload_and_can_be_filtered(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    controller.log("Something to remember")
    old = controller.log("Old event")
    old["time"] = (local_now() - timedelta(days=3)).isoformat(timespec="seconds")
    controller.events.remove(old)
    controller.events.appendleft(old)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    messages = [e["message"] for e in controller.events]
    assert "Something to remember" in messages and "Old event" in messages
    recent = controller.events_between(local_now() - timedelta(days=1), None)
    assert any(e["message"] == "Something to remember" for e in recent)
    assert not any(e["message"] == "Old event" for e in recent)


async def test_room_device_sits_under_the_hub_and_start_up_unavailable_is_no_warning(hass, hass_storage):
    from homeassistant.helpers import device_registry as dr

    hass.states.async_set(ROOM, "unavailable")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(registry, entry.entry_id)
    hub = next((d for d in devices if (DOMAIN, entry.entry_id) in d.identifiers), None)
    room = next((d for d in devices if (DOMAIN, room_id) in d.identifiers), None)
    assert hub is not None and room is not None and room.via_device_id == hub.id
    await controller.async_evaluate()
    line = next(e for e in controller.events if "is unavailable" in e["message"])
    assert "still starting up" in line["message"]
    assert controller.runtime[room_id].last_sent is None  # nothing was sent


async def test_missing_entity_raises_a_repair_issue_and_clears(hass, hass_storage):
    from datetime import timedelta

    from homeassistant.helpers import issue_registry as ir

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 20})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"extra_climates": ["climate.gone"]})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    issue_id = f"missing_{room_id}_thermostat_climate.gone"
    issues = ir.async_get(hass)
    await controller.async_evaluate()
    assert issues.async_get_issue(DOMAIN, issue_id) is None  # still in the startup grace

    controller._started_at -= timedelta(minutes=10)
    await controller.async_evaluate()
    issue = issues.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_key == "missing_thermostat"
    assert issue.translation_placeholders == {"entity": "climate.gone", "room": "Test room"}

    hass.states.async_set("climate.gone", "heat", {"temperature": 21})
    await controller.async_evaluate()
    assert issues.async_get_issue(DOMAIN, issue_id) is None


async def test_loads_store_with_unknown_keys_and_older_minor_version(hass, hass_storage):
    """Data from a newer version (unknown keys) and an older minor version still sets up."""
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_hvac_mode")
    store = _store()
    store["minor_version"] = 0  # runs the store migration hook
    data = store["data"]
    data["future_top"] = 1
    data["settings"]["future_setting"] = True
    data["settings"]["cutoff"]["hysteresis"] = 0.5
    data["settings"]["presence_rules"] = [{"state": "home", "profile": "Home", "priority": 1}]
    data["state"]["future_state"] = "x"
    entry = await _setup(hass, hass_storage, store=store)
    assert entry.state.name == "LOADED"
    controller = entry.runtime_data
    assert controller.data.profiles == ["Home"]
    assert controller.data.settings.presence_rules[0].profile == "Home"


async def test_unreadable_stored_holds_are_skipped(hass, hass_storage, caplog):
    """A hold saved with a NaN value is null in the file; it must not block the setup."""
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    span = {"started": local_now().isoformat(), "until": (local_now() + timedelta(hours=1)).isoformat()}
    good = {"rooms": None, "mode": "fixed", "value": 22.0, **span}
    store = _store()
    store["data"]["state"]["holds"] = [{**good, "value": None}, "broken", {"mode": "fixed"}, good]
    entry = await _setup(hass, hass_storage, store=store)
    assert entry.state.name == "LOADED"
    assert [h.value for h in entry.runtime_data.holds] == [22.0]
    assert caplog.text.count("Skipped an unreadable stored hold") == 3


async def test_diagnostics(hass, hass_storage):
    import json

    from homeassistant.helpers.json import JSONEncoder

    from custom_components.thermoplan.diagnostics import async_get_config_entry_diagnostics

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_hvac_mode")
    entry = await _setup(hass, hass_storage)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    json.dumps(diag, cls=JSONEncoder)  # the download must serialize
    room = diag["rooms"][0]
    assert room["name"] == "Test room"
    assert room["runtime"]["decision"]["reason"]
    assert room["model"]["n_heat"] == 0
    assert diag["entities"][ROOM]["state"] == "heat"
    assert diag["log"]
    assert diag["profiles"] == ["Home"]


async def test_diagnostics_hides_person_zone_and_calendar_text(hass, hass_storage):
    import json

    from homeassistant.helpers.json import JSONEncoder

    from custom_components.thermoplan.diagnostics import async_get_config_entry_diagnostics
    from custom_components.thermoplan.model import PresenceRule

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    hass.states.async_set("person.alex", "Work Alex", {"friendly_name": "Alex Smith", "latitude": 52.5, "longitude": 13.4})
    hass.states.async_set("calendar.family", "on", {"message": "Urlaub Mallorca", "location": "Palma", "all_day": True})
    async_mock_service(hass, "climate", "set_hvac_mode")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    settings = controller.data.settings
    settings.person_entities = ["person.alex"]
    settings.presence_rules = [PresenceRule("home", "Home"), PresenceRule("Work Alex", "Home", from_state="Gym Alex")]
    settings.features["calendar_away"] = {"enabled": True, "entity": "calendar.family", "match": "Urlaub Mallorca"}
    settings.features["free_calendar"] = {"enabled": True, "entity": "calendar.alex_mail_com", "match": "Frei"}
    settings.notify_service = "notify.mobile_app_pixel_9"
    controller.log("Could not notify via notify.mobile_app_pixel_9: timeout")
    controller.free_reason = "calendar event 'Urlaub Mallorca'"
    controller.log("Presence: person.alex changed from 'Gym Alex' to 'Work Alex'; no rule matches, profile unchanged")
    controller.log("Presence rule from 'Gym Alex' to 'Work Alex' removed: its profile 'Eco' no longer exists")
    controller.log("Away from calendar started ('Urlaub Mallorca', until 2026-12-01 10:00)")
    controller.log("Free day: calendar event 'Urlaub Mallorca'; using the blocks of Sunday")
    controller.log("Profile changed from 'Away' to 'Home' (presence rule: person.alex changed from 'not_home' to 'Gym Alex')")
    controller.log("Profile changed from 'Home' to 'Away' (presence rule: person.alex changed from 'Gym Alex' "
                   "to 'Work Alex' (kept for the delay))")

    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diag, cls=JSONEncoder)
    for secret in ("alex", "Alex", "Mallorca", "Palma", "52.5", "calendar.family", "pixel_9"):
        assert secret not in text, secret
    rules = diag["settings"]["presence_rules"]
    assert rules[0]["state"] == "home"  # not personal, stays readable
    assert rules[1]["state"] == rules[1]["from_state"] == "**REDACTED**"
    features = diag["settings"]["features"]
    # two calendars stay apart, so a report still shows whether both features use the same one
    assert features["free_calendar"]["entity"] == "calendar.**REDACTED**_1"
    assert features["calendar_away"]["entity"] == "calendar.**REDACTED**_2"
    assert diag["settings"]["notify_service"] == "notify.**REDACTED**"
    assert "Could not notify via notify.**REDACTED**: timeout" in text
    calendar = diag["entities"]["calendar.**REDACTED**_2"]
    assert calendar["state"] == "on" and calendar["attributes"]["all_day"] is True
    assert diag["entities"][ROOM]["state"] == "heat"
    assert "Presence: person.**REDACTED** changed from" in text
    assert "removed: its profile 'Eco' no longer exists" in text
    # profile names in the same line stay readable
    assert "Profile changed from 'Away' to 'Home' (presence rule: person.**REDACTED** changed from" in text


async def _diagnostics_without_persons(hass, entry) -> dict:
    import json

    from homeassistant.helpers.json import JSONEncoder

    from custom_components.thermoplan.diagnostics import async_get_config_entry_diagnostics

    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diag, cls=JSONEncoder)
    for secret in ("alex", "Alex", "person.sam", "Sam Smith", "52.5", "13.4", "uid123"):
        assert secret not in text, secret
    return diag


def _set_persons(hass) -> None:
    private = {"latitude": 52.5, "longitude": 13.4, "user_id": "uid123"}
    hass.states.async_set("person.alex", "Work Alex", {"friendly_name": "Alex Smith", **private})
    hass.states.async_set("person.sam", "home", {"friendly_name": "Sam Smith", **private})


@pytest.mark.parametrize("enabled", [True, False])
async def test_diagnostics_hides_person_used_for_occupancy(hass, hass_storage, enabled):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    _set_persons(hass)
    async_mock_service(hass, "climate", "set_hvac_mode")
    entry = await _setup(
        hass, hass_storage, {"occupancy_enabled": enabled, "occupancy_entity": "person.alex"},
        _store(person_entities=["person.sam"]),
    )
    diag = await _diagnostics_without_persons(hass, entry)
    # the two persons stay apart
    assert diag["entities"]["person.**REDACTED**_1"]["kind"] == "person"
    assert diag["rooms"][0]["config"]["occupancy_entity"] == "person.**REDACTED**_2"
    assert ("person.**REDACTED**_2" in diag["entities"]) is enabled


async def test_diagnostics_hides_members_of_an_occupancy_group(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    _set_persons(hass)
    hass.states.async_set("group.family", "home", {"entity_id": ["person.alex", "person.sam"]})
    async_mock_service(hass, "climate", "set_hvac_mode")
    entry = await _setup(hass, hass_storage, {"occupancy_enabled": True, "occupancy_entity": "group.family"})
    diag = await _diagnostics_without_persons(hass, entry)
    members = diag["entities"]["group.family"]["attributes"]["entity_id"]
    assert sorted(members) == ["person.**REDACTED**_1", "person.**REDACTED**_2"]


async def test_real_thermostat_unavailable_is_logged_and_warned(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 21})
    hass.states.async_set("climate.real", "unavailable")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    await controller.async_evaluate()
    assert any("Real thermostat climate.real is unavailable" in e["message"] for e in controller.events)
    assert f"{room_id}:real_unavailable" not in controller.warnings  # not long enough yet
    controller.runtime[room_id].real_unavail_since = local_now() - timedelta(hours=1)
    await controller.async_evaluate()
    assert f"{room_id}:real_unavailable" in controller.warnings
    hass.states.async_set("climate.real", "heat", {"temperature": 21, "current_temperature": 21})
    await controller.async_evaluate()
    assert f"{room_id}:real_unavailable" not in controller.warnings
    assert any("climate.real is available again" in e["message"] for e in controller.events)


async def test_not_reached_warning_names_the_likely_cause(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    # uncalibrated Better Thermostat: the TRV gets the target, measures the radiator's heat and barely opens
    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 18.5, "hvac_action": "idle"})
    hass.states.async_set("climate.real", "auto", {"temperature": 21, "current_temperature": 21.5, "level": 0.35})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    controller.runtime[room_id].unreach_since = local_now() - timedelta(hours=4)
    await controller.async_evaluate()
    text = controller.warnings[f"{room_id}:unreachable"]
    assert "Likely cause: valve only 35 % open; radiator thermostat setpoint equals the target (21 °C)" in text
    assert "measures 21.5 °C" in text


async def test_set_season_from_card(hass: HomeAssistant, hass_storage, hass_ws_client) -> None:
    """thermoplan/set_season changes only the season, without a reload, and the sensor shows start/end."""
    from homeassistant.helpers import entity_registry as er
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "websocket_api", {})
    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    sensor = next(
        e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.translation_key == "heating_season"
    )
    settings = controller.data.settings
    assert hass.states.get(sensor).attributes["start"] == "%02d-%02d" % tuple(settings.season_start)
    assert hass.states.get(sensor).attributes["end"] == "%02d-%02d" % tuple(settings.season_end)

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "thermoplan/set_season", "start": [9, 15], "end": [2, 29]})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data is controller  # no reload
    assert controller.data.settings.season_start == (9, 15)
    assert controller.data.settings.season_end == (2, 29)
    assert hass_storage[DOMAIN]["data"]["settings"]["season_start"] == [9, 15]
    assert hass.states.get(sensor).attributes["start"] == "09-15"
    assert hass.states.get(sensor).attributes["end"] == "02-29"

    for start, end in (([2, 30], [4, 30]), ([10, 1], [10, 1]), (["10", 1], [4, 30])):
        await client.send_json_auto_id({"type": "thermoplan/set_season", "start": start, "end": end})
        reply = await client.receive_json()
        assert not reply["success"] and reply["error"]["code"] == "invalid", (start, end)
    assert controller.data.settings.season_start == (9, 15)


async def test_warnings_and_notifications_use_the_language_of_home_assistant(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.config.language = "de"
    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 15, "hvac_action": "idle"})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.data.settings.features["warnings"] = {"enabled": True, "notify": True}
    sent = []

    async def notify(title, message):
        sent.append(message)

    controller.async_notify = notify
    await controller.async_evaluate()
    controller.runtime[room_id].unreach_since = local_now() - timedelta(hours=4, minutes=30)
    await controller.async_evaluate()
    text = controller.warnings[f"{room_id}:unreachable"]
    assert "die Solltemperatur von 21 °C wird seit 4,5 h nicht erreicht" in text
    assert text.endswith("Wahrscheinliche Ursache: Thermostat meldet „idle“, heizt nicht")
    assert sent == [text]
    # the log stays English like all its other events
    assert any(e["message"].startswith("Warning:") and "has not been reached for 4.5 h. Likely cause: the thermostat reports idle" in e["message"]
               for e in controller.events)

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 20.8})
    await controller.async_evaluate()
    assert any(e["message"].startswith("Resolved:") and "has not been reached" in e["message"] for e in controller.events)


async def test_window_notification_text_is_translated(hass, hass_storage):
    hass.config.language = "de"
    entry = await _setup(hass, hass_storage)
    text, logged = await entry.runtime_data.async_texts(
        "window_open_too_long", {"minutes": 12, "sensors": "Fenster links"}, {}
    )
    assert text == "Fenster seit 12 min offen (Fenster links)"
    assert logged == "Window open for 12 min (Fenster links)"


async def test_messages_exist_in_english_and_german():
    import json
    import re
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components" / "thermoplan" / "translations"
    en, de = (json.loads((folder / f"{lang}.json").read_text("utf-8"))["exceptions"] for lang in ("en", "de"))
    assert en.keys() == de.keys()
    for key in en:
        assert set(re.findall(r"{(\w+)}", en[key]["message"])) == set(re.findall(r"{(\w+)}", de[key]["message"])), key


async def _heat_up(hass, controller, room, start, minutes, real_setpoint=None, from_minute=0):
    """Feed the learner a heat-up of 2 °C per hour (setpoint 22 °C), one observation per minute."""
    from datetime import timedelta

    rt = controller.runtime[room.id]
    for i in range(from_minute, minutes + 1):
        hass.states.async_set(ROOM, "heat", {"temperature": 22, "current_temperature": round(18 + i / 30, 2)})
        if real_setpoint is not None:
            hass.states.async_set("climate.real", "heat", {"temperature": real_setpoint, "current_temperature": 18})
        await controller._learn_sample(room, rt, start + timedelta(minutes=i))
    # neither heating nor idle: ends the segment and stores its sample
    hass.states.async_set(ROOM, "heat", {"temperature": 30, "current_temperature": 30})
    await controller._learn_sample(room, rt, start + timedelta(minutes=minutes + 1))
    return controller.data.learning.get(room.id, {}).get("samples", [])


async def _learning_room(hass, hass_storage, room_data=None):
    from datetime import timedelta

    hass.states.async_set(ROOM, "heat", {"temperature": 22, "current_temperature": 18})
    hass.states.async_set("climate.real", "heat", {"temperature": 22, "current_temperature": 18})
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, room_data)
    controller = entry.runtime_data
    controller.data.settings.features = {"learning": {"enabled": True}}
    controller._started_at -= timedelta(hours=1)
    return controller, next(iter(controller.rooms.values()))


async def test_learns_a_normal_heat_up(hass, hass_storage):
    from custom_components.thermoplan.controller import local_now

    controller, room = await _learning_room(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    samples = await _heat_up(hass, controller, room, local_now(), 60, real_setpoint=22)
    assert [s["kind"] for s in samples] == ["heat"]


async def test_heat_ups_survive_a_summer_of_cool_downs(hass, hass_storage):
    from custom_components.thermoplan.controller import local_now

    controller, room = await _learning_room(hass, hass_storage)

    def stored(kind, day, rate):
        return {"kind": kind, "minutes": 60.0, "delta": rate * 60, "t_avg": 20.0, "t_out": 10.0, "rate": rate, "at": f"2026-{day}T08:00:00"}

    heat = [stored("heat", f"03-{d:02}", 0.03) for d in range(1, 31)]
    idle = [stored("idle", f"07-{d:02}", -0.01) for d in range(1, 31)] + [stored("idle", f"08-{d:02}", -0.01) for d in range(1, 11)]
    controller.data.learning[room.id] = {"samples": [*heat, *idle]}
    samples = await _heat_up(hass, controller, room, local_now(), 60)
    assert samples[:-1] == [*heat, *idle]  # 30 and 40 kept: each kind has its own limit
    assert samples[-1]["kind"] == "heat"
    assert controller.models[room.id].n_heat == 31

    controller.data.learning[room.id] = {"samples": [*heat, *heat, *idle]}
    samples = await _heat_up(hass, controller, room, local_now(), 60)
    assert [s["kind"] for s in samples].count("heat") == 40 and samples[-1]["kind"] == "heat"


async def test_no_learning_while_the_real_thermostat_does_not_follow(hass, hass_storage):
    from custom_components.thermoplan.controller import local_now

    # Better Thermostat restarting parks the valves at 5.5 °C: the room heats far slower than it could
    controller, room = await _learning_room(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    samples = await _heat_up(hass, controller, room, local_now(), 60, real_setpoint=5.5)
    assert samples == []
    assert controller.runtime[room.id].learn_paused.startswith("the real thermostat does not follow")
    assert any(e.get("kind") == "learning" and "Learning paused" in e["message"] for e in controller.events)


async def test_no_learning_while_starting_or_unavailable(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    controller, room = await _learning_room(hass, hass_storage)
    rt = controller.runtime[room.id]
    # Thermoplan itself has just started
    controller._started_at = start = local_now()
    assert await _heat_up(hass, controller, room, start, 13) == []
    assert rt.learn_paused == "starting"
    # the thermostat drops out in the middle of a heat-up and comes back
    controller._started_at -= timedelta(hours=1)
    start = local_now()
    rt.tracker.update(start, None, None, None)
    hass.states.async_set(ROOM, "unavailable", {})
    await controller._learn_sample(room, rt, start)
    assert rt.learn_paused == f"{ROOM} unavailable"
    # the first 15 minutes after it returns are ignored; a 14 minute rest is too short for a sample
    assert await _heat_up(hass, controller, room, start + timedelta(minutes=1), 15) == []
    assert rt.learn_paused == "thermostat starting up again" or rt.learn_paused is None
    # afterwards the heat-up is learned again, starting from when the thermostat settled
    samples = await _heat_up(hass, controller, room, start, 60, from_minute=16)
    assert len(samples) == 1 and samples[0]["minutes"] == 44
    assert rt.learn_paused is None


async def test_warning_when_better_thermostat_is_not_followed(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    # 2026-12-03: PID asked for 100 %, the Homematic IP TRV only got the room target and kept its valve half open
    bt = {"temperature": 22, "current_temperature": 20.5, "hvac_action": "heating",
          "calibration_balance": '{"climate.real": {"valve%": 100}}', "calibrator_health": {"climate.real": "healthy"}}
    trv = {"temperature": 22, "current_temperature": 23.5, "level": 0.4, "valve": 4, "hvac_action": "heating"}
    hass.states.async_set(ROOM, "heat", bt)
    hass.states.async_set("climate.real", "heat", trv)
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    rt = controller.runtime[room_id]
    now = local_now()
    controller._started_at = now - timedelta(days=1)

    controller._check_bt_effect(now)
    assert rt.bt_no_effect_since == now
    await controller._check_warnings(now)
    assert not any(k.endswith(":bt_no_effect") for k in controller.warnings)  # not for 60 min yet
    assert not controller.bt_ignored(rt, now)

    later = now + timedelta(minutes=61)
    controller._check_bt_effect(later)
    assert rt.bt_no_effect_since == now
    assert controller.bt_ignored(rt, later)
    assert "Better Thermostat" in controller._learning_pause(controller.rooms[room_id], rt, later)
    await controller._check_warnings(later)
    text = controller.warnings[f"{room_id}:bt_no_effect"]
    assert "100 %" in text and "valve only 40 % open" in text and "22 °C at 23.5 °C" in text
    assert "Target Temperature Based" in text

    # the TRV now follows (setpoint raised above its reading): cleared at once
    hass.states.async_set("climate.real", "heat", {**trv, "temperature": 30.5})
    controller._check_bt_effect(later)
    await controller._check_warnings(later)
    assert rt.bt_no_effect_since is None
    assert not any(k.endswith(":bt_no_effect") for k in controller.warnings)


async def test_bt_not_followed_skipped_and_device_hint(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    bt = {"temperature": 22, "current_temperature": 20.5,
          "calibration_balance": {"climate.real": {"valve%": 100}}, "calibrator_health": {"climate.real": "healthy"}}
    trv = {"temperature": 10, "current_temperature": 21, "level": 0}
    hass.states.async_set(ROOM, "heat", bt)
    hass.states.async_set("climate.real", "heat", trv)
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage, {"real_enabled": True, "real_entity": "climate.real"})
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    rt = controller.runtime[room_id]
    now = local_now()

    controller._started_at = now  # still starting
    controller._check_bt_effect(now)
    assert rt.bt_no_effect_since is None
    controller._started_at = now - timedelta(days=1)
    hass.states.async_set(ROOM, "heat", {**bt, "window_open": True})  # Better Thermostat's window
    controller._check_bt_effect(now)
    assert rt.bt_no_effect_since is None
    hass.states.async_set(ROOM, "heat", {**bt, "calibration_balance": "{broken"})  # no demand known
    controller._check_bt_effect(now)
    assert rt.bt_no_effect_since is None
    hass.states.async_set("climate.real", "unavailable", trv)
    hass.states.async_set(ROOM, "heat", bt)
    controller._check_bt_effect(now)
    assert rt.bt_no_effect_since is None

    # the TRV is not healthy: point at batteries and radio instead of the calibration
    hass.states.async_set("climate.real", "heat", trv)
    hass.states.async_set(ROOM, "heat", {**bt, "calibrator_health": {"climate.real": "degraded"}})
    controller._check_bt_effect(now)
    rt.bt_no_effect_since = now - timedelta(minutes=90)  # the state changes above evaluate on their own
    await controller._check_warnings(now)
    text = controller.warnings[f"{room_id}:bt_no_effect"]
    assert "batteries" in text and "Target Temperature Based" not in text

    # the warnings switch off: nothing shown
    controller.data.settings.features["warnings"] = {**controller.data.settings.feature("warnings"), "enabled": False}
    await controller._check_warnings(now)
    assert controller.warnings == {}


FAN = "fan.ceiling"
FAN_ATTRS = {"supported_features": 1 | 4 | 16 | 32, "percentage_step": 1.0, "percentage": 0, "direction": "forward"}


async def _fan_setup(hass, hass_storage, room=None, fan_state="off"):
    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 20})
    hass.states.async_set(FAN, fan_state, FAN_ATTRS)
    async_mock_service(hass, "climate", "set_temperature")
    calls = []
    for service in ("turn_on", "turn_off", "set_percentage", "set_direction", "set_preset_mode"):
        calls_for = async_mock_service(hass, "fan", service)
        calls.append(calls_for)
    entry = await _setup(hass, hass_storage, {
        "fan_enabled": True, "fan_entity": FAN, "fan_speed": 40, "fan_direction": "reverse",
        "window_sensors": ["binary_sensor.window"], **(room or {}),
    })
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    await hass.async_block_till_done()

    def sent():
        return sorted(((c.service, {k: v for k, v in c.data.items() if k != "entity_id"}) for cs in calls for c in cs),
                      key=lambda x: x[0])

    return controller, room_id, sent, calls


async def test_fan_runs_in_season_and_stops_for_an_open_window(hass, hass_storage):
    controller, room_id, sent, calls = await _fan_setup(hass, hass_storage)
    assert sent() == [("set_direction", {"direction": "reverse"}), ("turn_on", {"percentage": 40})]
    assert controller.data.state.fan_on_by_us == [FAN]
    rt = controller.runtime[room_id]
    assert (rt.fan_state, rt.fan_reason) == ("on", "season")
    sensor = next(s for s in hass.states.async_all("sensor") if s.attributes.get("fan_entity") == FAN)
    assert sensor.attributes["fan"] == "on"

    hass.states.async_set(FAN, "on", {**FAN_ATTRS, "percentage": 40, "direction": "reverse"})
    for c in calls:
        c.clear()
    await controller.async_evaluate()
    assert sent() == []  # already there: no command every minute

    hass.states.async_set("binary_sensor.window", "on")
    await controller.async_evaluate()
    await hass.async_block_till_done()
    assert sent() == [("turn_off", {})]
    assert rt.fan_reason == "window"
    assert any(e.get("kind") == "fan" and "window" in e["message"] for e in controller.events)


async def test_fan_left_alone_outside_season_and_when_not_ours(hass, hass_storage, freezer):
    freezer.move_to("2026-04-15T10:00:00+00:00")  # a fixed day outside the season set below
    controller, room_id, sent, calls = await _fan_setup(hass, hass_storage, {"fan_min_target": 25.0}, fan_state="on")
    assert sent() == []  # target 21 is below 25: off wanted, but the fan was not turned on by Thermoplan
    assert controller.runtime[room_id].fan_reason == "low_target"
    controller.data.settings.season_start, controller.data.settings.season_end = (1, 1), (1, 2)
    await controller.async_evaluate()
    assert sent() == [] and controller.runtime[room_id].fan_reason == "out_of_season"


async def test_fan_changed_by_hand_is_left_alone(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    controller, room_id, sent, calls = await _fan_setup(hass, hass_storage, {"fan_manual_minutes": 30})
    rt = controller.runtime[room_id]
    hass.states.async_set(FAN, "on", {**FAN_ATTRS, "percentage": 40, "direction": "reverse"})
    await controller.async_evaluate()
    hass.states.async_set(FAN, "on", {**FAN_ATTRS, "percentage": 90, "direction": "reverse"})
    await controller.async_evaluate()
    assert rt.fan_state == "on"  # within the grace after our command: the fan may still be catching up
    rt.fan_sent_at = local_now() - timedelta(minutes=2)
    for c in calls:
        c.clear()
    await controller.async_evaluate()
    assert rt.fan_state == "manual" and sent() == []
    assert FAN not in controller.data.state.fan_on_by_us
    hass.states.async_set("binary_sensor.window", "on")
    await controller.async_evaluate()
    assert sent() == []  # paused: not even the window turns it off
    rt.fan_manual_until = local_now() - timedelta(minutes=1)
    await controller.async_evaluate()
    assert sent() == []  # the fan is the user's now; Thermoplan only turns off fans it turned on
    assert rt.fan_reason == "window"


async def test_fan_unavailable_is_warned_and_released_when_switched_off(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    controller, room_id, sent, calls = await _fan_setup(hass, hass_storage)
    hass.states.async_set(FAN, "unavailable")
    await controller.async_evaluate()
    controller.runtime[room_id].fan_unavail_since = local_now() - timedelta(hours=1)
    await controller.async_evaluate()
    assert f"{room_id}:fan_unavailable" in controller.warnings
    assert "fan" in controller.warnings[f"{room_id}:fan_unavailable"]

    hass.states.async_set(FAN, "on", {**FAN_ATTRS, "percentage": 40})
    controller.rooms[room_id].fan_enabled = False
    for c in calls:
        c.clear()
    await controller.async_evaluate()
    await hass.async_block_till_done()
    assert sent() == [("turn_off", {})]
    assert controller.data.state.fan_on_by_us == []


async def test_services_respect_user_permissions(hass, hass_storage, hass_read_only_user, hass_admin_user):
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized, UnknownUser

    hass.states.async_set(ROOM, "heat", {"temperature": 15})
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_hvac_mode")
    controller = (await _setup(hass, hass_storage)).runtime_data
    calls = [
        ("hold", {"temperature": 25}), ("hold", {"rooms": ["Test room"], "temperature": 25}), ("boost", {}),
        ("cancel_hold", {}), ("set_profile", {"profile": "Home"}), ("set_away", {"days": 3}),
    ]
    for service, data in calls:
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, service, data, blocking=True, context=Context(user_id=hass_read_only_user.id)
            )
    with pytest.raises(UnknownUser):
        await hass.services.async_call(DOMAIN, "boost", {}, blocking=True, context=Context(user_id="gone"))
    assert not controller.holds and not controller.away_active

    for context in (Context(user_id=hass_admin_user.id), Context()):  # Context() = an automation
        for service, data in calls:
            await hass.services.async_call(DOMAIN, service, data, blocking=True, context=context)
        assert controller.away_active
        await hass.services.async_call(DOMAIN, "set_away", {"days": 0}, blocking=True, context=context)


async def test_thermostat_left_off_is_shown_warned_about_and_reset_is_logged(hass, hass_storage):
    from datetime import timedelta

    from custom_components.thermoplan.controller import local_now

    hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": 18})
    async_mock_service(hass, "climate", "set_hvac_mode")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    room_id = next(iter(controller.rooms))
    room, rt, key = controller.rooms[room_id], controller.runtime[room_id], f"{room_id}:left_off"
    controller.data.room_plans[room_id] = {"Home": "s"}
    await controller.async_evaluate()
    assert controller.left_off(room, rt) == []

    hass.states.async_set(ROOM, "off", {"temperature": 21, "current_temperature": 18})
    await controller.async_evaluate()
    await hass.async_block_till_done()
    assert controller.left_off(room, rt) == [ROOM]
    assert any(s.attributes.get("thermostats_off") == [ROOM] for s in hass.states.async_all("sensor"))
    assert key not in controller.warnings  # not for 30 min yet

    rt.left_off_since = local_now() - timedelta(minutes=31)
    await controller.async_evaluate()
    assert ROOM in controller.warnings[key] and "21 °C" in controller.warnings[key]

    # an open window explains it
    hass.states.async_set(ROOM, "off", {"temperature": 21, "current_temperature": 18, "window_open": True})
    await controller.async_evaluate()
    assert controller.left_off(room, rt) == [] and key not in controller.warnings

    # warm enough: shown, but no warning
    hass.states.async_set(ROOM, "off", {"temperature": 21, "current_temperature": 22})
    await controller.async_evaluate()
    assert controller.left_off(room, rt) == [ROOM] and rt.left_off_since is None

    await controller.async_clear_overrides()
    messages = [e["message"] for e in controller.events]
    assert "Reset requested for all rooms" in messages
    assert any(m.startswith("Reset: ") and ROOM in m and "switched on again" in m for m in messages)


async def test_reset_without_a_manual_change_is_logged(hass, hass_storage):
    hass.states.async_set(ROOM, "heat", {"temperature": 21})
    async_mock_service(hass, "climate", "set_hvac_mode")
    async_mock_service(hass, "climate", "set_temperature")
    entry = await _setup(hass, hass_storage)
    controller = entry.runtime_data
    controller.data.state.off_by_us.clear()
    await controller.async_clear_overrides(next(iter(controller.rooms)))
    assert any(e["message"] == "Reset: no manual change to clear" for e in controller.events)
