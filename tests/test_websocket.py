"""Websocket API tests (skipped without HA installed)."""

from pathlib import Path

import pytest

pytest.importorskip("homeassistant")

from homeassistant.setup import async_setup_component  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.thermoplan.const import DOMAIN  # noqa: E402


async def _client(hass, hass_ws_client):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return await hass_ws_client(hass)


async def test_profiles_and_schedule_roundtrip(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    await client.send_json_auto_id(
        {"type": "thermoplan/set_profiles", "profiles": ["Home", "Away"]}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()

    schedule = {"name": "s", "default_target": 16, "days": {"0": [[420, 1500, 20.0]]}}
    await client.send_json_auto_id({"type": "thermoplan/set_schedule", "schedule": schedule})
    assert (await client.receive_json())["success"]

    await client.send_json_auto_id({"type": "thermoplan/get"})
    result = (await client.receive_json())["result"]
    assert result["profiles"] == ["Home", "Away"]
    assert result["schedules"]["s"]["days"]["0"] == [[420, 1500, 20.0]]


async def test_overlapping_schedule_rejected(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    bad = {"name": "bad", "days": {"0": [[0, 600, 20], [500, 700, 18]]}}
    await client.send_json_auto_id({"type": "thermoplan/set_schedule", "schedule": bad})
    response = await client.receive_json()
    assert not response["success"]
    assert response["error"]["code"] == "invalid"


async def test_import_schedy_creates_rooms(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    sample = (Path(__file__).parent / "fixtures" / "schedy_sample.yaml").read_text(encoding="utf-8")
    await client.send_json_auto_id({"type": "thermoplan/import_schedy", "yaml": sample})
    response = await client.receive_json()
    assert response["success"], response
    report = response["result"]
    assert sorted(report["rooms_created"]) == ["badezimmer", "schlafzimmer"]
    assert "grundwaerme_preset1" in report["schedules"]
    await hass.async_block_till_done()

    await client.send_json_auto_id({"type": "thermoplan/get"})
    result = (await client.receive_json())["result"]
    assert len(result["rooms"]) == 2
    assert "Aus" in result["profiles"]
    plans = result["room_plans"]
    bath = next(r["id"] for r in result["rooms"] if r["name"] == "Badezimmer")
    assert plans[bath]["Aus"] == "alles_aus_preset2"


async def test_rename_profile_keeps_plans(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    await client.send_json_auto_id({"type": "thermoplan/set_profiles", "profiles": ["Home"]})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    controller.data.room_plans["r1"] = {"Home": "s"}
    controller.data.state.active_profile = "Home"

    await client.send_json_auto_id(
        {"type": "thermoplan/set_profiles", "profiles": ["Daily"], "renames": {"Home": "Daily"}}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    assert controller.data.room_plans["r1"] == {"Daily": "s"}
    assert controller.data.state.active_profile == "Daily"


async def test_save_and_delete_room(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    await client.send_json_auto_id(
        {
            "type": "thermoplan/save_room",
            "name": "Office",
            "data": {"climate_entity": "climate.office", "override_minutes": 30},
        }
    )
    response = await client.receive_json()
    assert response["success"], response
    room_id = response["result"]["room_id"]
    await hass.async_block_till_done()

    await client.send_json_auto_id({"type": "thermoplan/get"})
    rooms = (await client.receive_json())["result"]["rooms"]
    assert rooms[0]["name"] == "Office"
    assert rooms[0]["override_minutes"] == 30
    assert rooms[0]["off_mode"] == "hvac_off"

    await client.send_json_auto_id(
        {
            "type": "thermoplan/save_room",
            "room_id": room_id,
            "name": "Study",
            "data": {"climate_entity": "climate.office", "off_mode": "fixed", "off_target": 4.5},
        }
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    await client.send_json_auto_id({"type": "thermoplan/get"})
    rooms = (await client.receive_json())["result"]["rooms"]
    assert rooms[0]["name"] == "Study" and rooms[0]["off_mode"] == "fixed"

    await client.send_json_auto_id({"type": "thermoplan/delete_room", "room_id": room_id})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    await client.send_json_auto_id({"type": "thermoplan/get"})
    assert (await client.receive_json())["result"]["rooms"] == []


async def test_invalid_room_rejected(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    await client.send_json_auto_id(
        {"type": "thermoplan/save_room", "name": "X", "data": {"climate_entity": "light.x"}}
    )
    assert not (await client.receive_json())["success"]


async def test_room_fan_settings_are_validated(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)

    async def save(name, **fan):
        await client.send_json_auto_id({"type": "thermoplan/save_room", "name": name,
                                        "data": {"climate_entity": f"climate.{name.lower()}", **fan}})
        response = await client.receive_json()
        await hass.async_block_till_done()
        return response

    ok = {"fan_enabled": True, "fan_entity": "fan.ceiling", "fan_on_minutes": 10, "fan_every_minutes": 30,
          "fan_direction": "reverse", "fan_quiet_enabled": True, "fan_quiet_start": 1320, "fan_quiet_end": 420}
    assert (await save("A", **ok))["success"]
    for bad in (
        {"fan_entity": "switch.ceiling"},
        {"fan_on_minutes": 30},
        {"fan_quiet_end": 1320},
        {"fan_speed": 0},
        {"fan_direction": "up"},
        {"fan_entity": None},
    ):
        assert not (await save("B", **{**ok, "fan_entity": "fan.other", **bad}))["success"], bad
    response = await save("C", **ok)  # the same fan in a second room
    assert not response["success"] and "already used" in response["error"]["message"]
    assert (await save("D", fan_enabled=False, fan_entity="fan.ceiling"))["success"]  # switched off: no conflict


async def test_rename_updates_away_profile(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    await client.send_json_auto_id({"type": "thermoplan/set_profiles", "profiles": ["Home", "Eco"]})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    controller.data.settings.away_profile = "Eco"

    await client.send_json_auto_id(
        {"type": "thermoplan/set_profiles", "profiles": ["Home", "Saving"], "renames": {"Eco": "Saving"}}
    )
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    assert controller.data.settings.away_profile == "Saving"

    await client.send_json_auto_id({"type": "thermoplan/set_profiles", "profiles": ["Home"]})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    controller = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    assert controller.data.settings.away_profile is None


async def test_import_dry_run_changes_nothing(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    sample = (Path(__file__).parent / "fixtures" / "schedy_sample.yaml").read_text(encoding="utf-8")
    await client.send_json_auto_id({"type": "thermoplan/import_schedy", "yaml": sample, "dry_run": True})
    response = await client.receive_json()
    assert response["success"], response
    assert response["result"]["dry_run"] is True
    assert sorted(response["result"]["rooms_created"]) == ["badezimmer", "schlafzimmer"]
    await hass.async_block_till_done()

    await client.send_json_auto_id({"type": "thermoplan/get"})
    result = (await client.receive_json())["result"]
    assert result["rooms"] == [] and result["schedules"] == {} and result["profiles"] == []


async def test_export_and_restore_roundtrip(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)

    async def call(payload):
        await client.send_json_auto_id(payload)
        response = await client.receive_json()
        await hass.async_block_till_done()
        return response

    assert (await call({"type": "thermoplan/set_profiles", "profiles": ["Home", "Off"]}))["success"]
    schedule = {"name": "day", "default_target": 17, "days": {"0": [[420, 1320, 21.0]]}}
    assert (await call({"type": "thermoplan/set_schedule", "schedule": schedule}))["success"]
    room = await call({"type": "thermoplan/save_room", "name": "Office", "data": {"climate_entity": "climate.office"}})
    room_id = room["result"]["room_id"]
    assert (await call({"type": "thermoplan/set_room_plan", "room_id": room_id, "plan": {"Home": "day"}}))["success"]

    export = (await call({"type": "thermoplan/export"}))["result"]
    assert export["rooms"][0]["plan"] == {"Home": "day"}

    # a bad edit: schedule deleted, room renamed, an extra room
    assert (await call({"type": "thermoplan/delete_schedule", "name": "day"}))["success"]
    await call({"type": "thermoplan/save_room", "room_id": room_id, "name": "Study", "data": {"climate_entity": "climate.office"}})
    await call({"type": "thermoplan/save_room", "name": "WC", "data": {"climate_entity": "climate.wc"}})

    preview = await call({"type": "thermoplan/restore", "config": export, "remove_rooms": True, "dry_run": True})
    assert preview["success"], preview
    assert preview["result"]["rooms_updated"] == ["Office"]
    assert preview["result"]["rooms_removed"] == ["WC"]
    rooms = (await call({"type": "thermoplan/get"}))["result"]["rooms"]
    assert len(rooms) == 2  # the dry run changed nothing

    assert (await call({"type": "thermoplan/restore", "config": export, "remove_rooms": True}))["success"]
    result = (await call({"type": "thermoplan/get"}))["result"]
    assert [r["name"] for r in result["rooms"]] == ["Office"]
    assert result["rooms"][0]["id"] == room_id
    assert result["room_plans"][room_id] == {"Home": "day"}
    assert "day" in result["schedules"] and result["profiles"] == ["Home", "Off"]


async def test_restore_rejects_other_files(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    await client.send_json_auto_id({"type": "thermoplan/restore", "config": {"hello": 1}})
    response = await client.receive_json()
    assert not response["success"] and response["error"]["code"] == "invalid"


SAMPLE = {"kind": "heat", "minutes": 60.0, "delta": 1.2, "t_avg": 20.0, "t_out": 5.0, "rate": 0.02, "at": "2026-11-01T08:00:00"}


def _controller(hass):
    return hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data


async def _call(hass, client, payload):
    await client.send_json_auto_id(payload)
    response = await client.receive_json()
    await hass.async_block_till_done()
    assert response["success"], response
    return response["result"]


async def _room_with_history(hass, client, name):
    data = {"climate_entity": f"climate.{name.lower()}"}
    room_id = (await _call(hass, client, {"type": "thermoplan/save_room", "name": name, "data": data}))["room_id"]
    controller = _controller(hass)
    controller.data.learning[room_id] = {"samples": [dict(SAMPLE)]}
    controller.data.stats[room_id] = {"2026-11-01": 30.0}
    await controller._store.async_save(controller.data)
    return room_id


async def test_history_is_exported_on_request_and_restored_into_new_rooms(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    old = [await _room_with_history(hass, client, name) for name in ("Office", "Bath", "Hall")]
    assert "stats" not in (await _call(hass, client, {"type": "thermoplan/export"}))["rooms"][0]
    export = await _call(hass, client, {"type": "thermoplan/export", "include_history": True})
    assert export["rooms"][0]["samples"] == [SAMPLE] and export["rooms"][0]["stats"] == {"2026-11-01": 30.0}

    for room_id in old:
        await _call(hass, client, {"type": "thermoplan/delete_room", "room_id": room_id})
    stored = hass_storage[DOMAIN]["data"]
    assert stored["learning"] == {} and stored["stats"] == {}

    # several new rooms: each one reloads the entry, none may lose its history on the way
    report = await _call(hass, client, {"type": "thermoplan/restore", "config": export})
    assert [r["room"] for r in report["history"]] == ["Office", "Bath", "Hall"]
    controller = _controller(hass)
    assert len(controller.rooms) == 3 and not set(controller.rooms) & set(old)
    for room_id in controller.rooms:
        assert controller.data.learning[room_id] == {"samples": [SAMPLE]}
        assert controller.data.stats[room_id] == {"2026-11-01": 30.0}
        assert controller.models[room_id].n_heat == 1


async def test_history_goes_with_rooms_removed_by_a_restore(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    office = await _room_with_history(hass, client, "Office")
    export = await _call(hass, client, {"type": "thermoplan/export"})
    await _room_with_history(hass, client, "Bath")
    await _call(hass, client, {"type": "thermoplan/restore", "config": export, "remove_rooms": True})
    stored = hass_storage[DOMAIN]["data"]
    assert list(stored["learning"]) == [office] and list(stored["stats"]) == [office]


async def test_history_of_a_room_deleted_in_home_assistant_is_dropped(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)
    office = await _room_with_history(hass, client, "Office")
    bath = await _room_with_history(hass, client, "Bath")
    hass.config_entries.async_remove_subentry(_controller(hass).entry, bath)
    await hass.async_block_till_done()
    data = _controller(hass).data
    assert list(data.learning) == [office] and list(data.stats) == [office]


async def test_invalid_settings_are_not_saved(hass, hass_storage, hass_ws_client):
    client = await _client(hass, hass_ws_client)

    async def call(msg: dict) -> dict:
        await client.send_json_auto_id(msg)
        response = await client.receive_json()
        await hass.async_block_till_done()
        return response

    before = (await call({"type": "thermoplan/get"}))["result"]["settings"]
    bad = {**before, "season_start": ["a", "b"]}
    config = {"format": "thermoplan", "version": 1, "profiles": ["Home"], "settings": bad}
    for msg in ({"type": "thermoplan/set_settings", "settings": bad}, {"type": "thermoplan/restore", "config": config}):
        response = await call(msg)
        assert response["error"]["code"] == "invalid"
        assert "season_start" in response["error"]["message"]
    assert (await call({"type": "thermoplan/get"}))["result"]["settings"] == before
    assert (await call({"type": "thermoplan/set_settings", "settings": before}))["success"]


@pytest.mark.parametrize("persons", [["person.alex", "light.lamp"], ["person.alex", 5], "person.alex", ["person.<b>"]])
async def test_invalid_persons_are_not_saved(hass, hass_storage, hass_ws_client, persons):
    client = await _client(hass, hass_ws_client)

    async def call(msg: dict) -> dict:
        await client.send_json_auto_id(msg)
        response = await client.receive_json()
        await hass.async_block_till_done()
        return response

    before = (await call({"type": "thermoplan/get"}))["result"]["settings"]
    bad = {**before, "person_entities": persons}
    config = {"format": "thermoplan", "version": 1, "profiles": ["Home"], "settings": bad}
    for msg in ({"type": "thermoplan/set_settings", "settings": bad}, {"type": "thermoplan/restore", "config": config}):
        response = await call(msg)
        assert response["error"]["code"] == "invalid"
        assert "person_entities" in response["error"]["message"]
    assert (await call({"type": "thermoplan/get"}))["result"]["settings"] == before
