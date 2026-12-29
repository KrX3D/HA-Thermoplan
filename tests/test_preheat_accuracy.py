"""Preheating results: planned and actual time of each heat-up."""

from datetime import datetime, timedelta

import pytest

pytest.importorskip("homeassistant")

from pytest_homeassistant_custom_component.common import async_mock_service  # noqa: E402

from custom_components.thermoplan import controller as controller_module  # noqa: E402
from custom_components.thermoplan.engine.learning import Model  # noqa: E402
from custom_components.thermoplan.engine.schedule import Block, Schedule  # noqa: E402

from test_controller import ROOM, _setup  # noqa: E402

DAY = datetime(2026, 12, 24)


@pytest.fixture
async def room(hass, hass_storage, monkeypatch):
    """A room that is preheated for 07:00; ``at(hour, minute, temperature)`` evaluates at that time."""
    clock = [DAY.replace(hour=5)]
    monkeypatch.setattr(controller_module, "local_now", lambda: clock[0])
    hass.states.async_set(ROOM, "heat", {"temperature": 18, "current_temperature": 18})
    async_mock_service(hass, "climate", "set_temperature")
    controller = (await _setup(hass, hass_storage)).runtime_data
    controller._started_at = DAY
    controller.data.settings.features = {"learning": {"enabled": True}}
    room_id = next(iter(controller.rooms))
    controller.data.schedules["s"] = Schedule("s", {DAY.weekday(): (Block(0, 420, 18.0), Block(420, 1440, 21.0))}, None)
    controller.data.room_plans[room_id] = {"Home": "s"}
    controller.models[room_id] = Model(k=None, power=0.06, n_heat=5, n_idle=0)  # 18 -> 21 °C in 50 min

    async def at(hour, minute, temperature, **attrs):
        clock[0] = DAY.replace(hour=hour, minute=minute)
        hass.states.async_set(ROOM, "heat", {"temperature": 21, "current_temperature": temperature, **attrs})
        await hass.async_block_till_done()
        await controller.async_evaluate()

    controller.at = at
    controller.results = lambda: controller.learning_overview()["rooms"][0]["heatups"]
    controller.messages = lambda: [e["message"] for e in controller.events if e.get("kind") == "learning"]
    return controller


async def test_preheating_result_is_stored_and_logged(room):
    await room.at(6, 0, 18)
    assert not any(rt.heatup for rt in room.runtime.values())
    await room.at(6, 5, 18)  # 50 min + 5 min reserve before 07:00
    await room.at(6, 40, 20)
    assert room.results() == []
    await room.at(7, 25, 20.8)
    [result] = room.results()
    assert (result["result"], result["planned"], result["actual"], result["offset"]) == ("late", 50, 80, 25)
    assert result["due"] == "2026-12-24T07:00:00" and result["left"] is None
    assert "Preheating result: warm 25 min after 07:00 (planned 50 min, took 80 min)" in room.messages()
    await room.at(7, 26, 21)
    assert len(room.results()) == 1

    await room.async_reset_learning()
    assert room.results() == []


async def test_open_window_is_not_rated(room):
    await room.at(6, 5, 18)
    await room.at(6, 20, 18.5, window_open=True)
    await room.at(6, 25, 18.5, window_open=True)
    await room.at(7, 0, 21)
    assert room.results() == []
    assert "Preheating for 07:00 not rated: window open" in room.messages()


async def test_preheating_that_never_heated_is_ignored(room):
    room.data.settings.season_start, room.data.settings.season_end = (3, 1), (4, 1)
    await room.at(6, 5, 18)
    await room.at(6, 10, 18)
    await room.at(6, 50, 21)
    assert room.results() == [] and not any("not rated" in m for m in room.messages())


def _schedule(name, *blocks):
    return Schedule(name, {DAY.weekday(): tuple(Block(*b) for b in blocks)}, None)


async def _switch_profile(room, room_id):
    room.data.profiles = ["Home", "Eco"]
    room.data.schedules["eco"] = _schedule("eco", (0, 1440, 17.0))
    room.data.room_plans[room_id]["Eco"] = "eco"
    await room.async_set_profile("Eco")


async def _change_plan(room, room_id):
    room.data.schedules["eco"] = _schedule("eco", (0, 1440, 17.0))
    await room.async_set_room_plan(room_id, {"Home": "eco"})


async def _edit_schedule(room, room_id):
    await room.async_set_schedule(_schedule("s", (0, 1440, 17.0)))


@pytest.mark.parametrize("change", [_switch_profile, _change_plan, _edit_schedule])
@pytest.mark.parametrize("kind", ["preheat", "coast"])
async def test_a_change_of_the_schedule_in_use_ends_preheating_and_coasting(room, change, kind):
    [(room_id, rt)] = room.runtime.items()
    if kind == "coast":
        room.data.schedules["s"] = _schedule("s", (0, 420, 21.0), (420, 1440, 18.0))
        room.models[room_id] = Model(k=0.0001, power=0.06, n_heat=5, n_idle=5)
    await room.at(6, 30, 18 if kind == "preheat" else 22)
    assert (rt.learning, rt.target) == (kind, 21.0 if kind == "preheat" else 18.0)

    await change(room, room_id)
    assert (rt.learning, rt.learn_state, rt.heatup, rt.target) == (None, None, None, 17.0)
    assert rt.next_target != 21.0
    assert any("stopped: the schedule in use changed" in m for m in room.messages())
    await room.at(7, 30, 21)
    assert room.results() == []


async def test_removing_the_plan_ends_preheating(room):
    [(room_id, rt)] = room.runtime.items()
    await room.at(6, 30, 18)
    await room.async_set_room_plan(room_id, {})
    assert (rt.learning, rt.learn_state, rt.heatup, rt.target) == (None, None, None, None)
    assert "Preheating stopped: the schedule in use changed" in room.messages()


async def test_preheating_goes_on_when_the_new_profile_uses_the_same_schedule(room):
    [(room_id, rt)] = room.runtime.items()
    room.data.profiles = ["Home", "Guests"]
    room.data.room_plans[room_id]["Guests"] = "s"
    await room.at(6, 30, 18)
    await room.at(6, 31, 18)
    held, heatup = rt.learn_state, rt.heatup
    await room.async_set_profile("Guests")
    assert rt.learn_state is held and rt.heatup is heatup and rt.target == 21.0


async def test_preheating_is_planned_again_for_the_new_schedule(room):
    [(room_id, rt)] = room.runtime.items()
    await room.at(6, 30, 18)
    await room.async_set_schedule(_schedule("s", (0, 435, 18.0), (435, 1440, 22.0)))
    assert (rt.learning, rt.target) == ("preheat", 22.0)
    assert rt.learn_state["until"] == rt.heatup.due == DAY.replace(hour=7, minute=15)


async def test_target_out_of_reach_preheats_as_early_as_allowed(room):
    room_id = next(iter(room.rooms))
    # 0.01 / 0.001 = 10 °C above outdoor at most, and without an outdoor temperature 10 °C is assumed: never 21 °C
    room.models[room_id] = Model(k=0.001, power=0.01, n_heat=5, n_idle=5)
    rt = room.runtime[room_id]
    await room.at(4, 59, 18)
    assert rt.learning is None
    assert (rt.preheat_start, rt.preheat_minutes) == (DAY.replace(hour=5), None)
    await room.at(5, 0, 18)  # 120 min (longest preheating) before 07:00
    assert rt.learning == "preheat" and rt.decision.target == 21.0
    assert (rt.preheat_start, rt.preheat_minutes) == (DAY.replace(hour=5), None)
    [message] = [m for m in room.messages() if m.startswith("Preheating started")]
    assert "21 °C is out of reach" in message and "as early as allowed (120 min)" in message
    await room.at(7, 25, 21)
    assert room.results() == []  # no predicted time to compare with
