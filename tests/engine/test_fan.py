"""Room fan: when it runs and which commands bring it there."""

from dataclasses import replace

from custom_components.thermoplan.engine.fan import (
    FanConfig,
    FanInputs,
    FanWanted,
    fan_commands,
    fan_wanted,
    in_quiet,
    interval_on,
    unsupported,
)

BASE = FanInputs(
    season=True, away=False, window=False, room_off=False, target=21.0, empty=False,
    preheat=False, heating=False, minutes_since_heating=None, minute_of_day=600, clock=0,
)
CFG = FanConfig(speed=30, direction="reverse")


def want(cfg=CFG, **kw):
    return fan_wanted(cfg, replace(BASE, **kw))


def test_continuous_in_season():
    w = want()
    assert (w.on, w.reason, w.percentage, w.direction) == (True, "season", 30, "reverse")


def test_stop_reasons_in_order():
    assert want(season=False, window=True).reason == "out_of_season"
    assert want(away=True, window=True).reason == "away"
    assert want(window=True, room_off=True).reason == "window"
    assert want(room_off=True).reason == "room_off"
    assert want(empty=True).on  # occupancy not used
    assert want(replace(CFG, use_occupancy=True), empty=True).reason == "empty"
    quiet = replace(CFG, quiet=True, quiet_start=22 * 60, quiet_end=7 * 60)
    assert want(quiet, minute_of_day=23 * 60).reason == "quiet"
    assert want(quiet, minute_of_day=6 * 60).reason == "quiet"
    assert want(quiet, minute_of_day=7 * 60).on


def test_interval_follows_the_clock():
    cfg = replace(CFG, on_minutes=10, every_minutes=30)
    assert [want(cfg, clock=c).on for c in (0, 9, 10, 29, 30, 39, 40)] == [True, True, False, False, True, True, False]
    assert want(cfg, clock=0).reason == "interval_on"
    assert want(cfg, clock=15).reason == "interval_off"


def test_low_target_stops_unless_allowed():
    assert want(target=17.0).reason == "low_target"
    assert want(target=19.0).on
    assert want(replace(CFG, low_target_run=True), target=17.0).on


def test_preheat_boost_wins_over_low_target_and_interval():
    cfg = replace(CFG, boost=True, boost_speed=70, on_minutes=10, every_minutes=30, preset="auto")
    w = want(cfg, preheat=True, target=17.0, clock=15)
    assert (w.on, w.reason, w.percentage, w.preset) == (True, "preheat", 70, None)
    assert want(cfg, preheat=True, window=True).reason == "window"  # stops still apply
    assert want(replace(cfg, boost=False), preheat=True, target=17.0).reason == "low_target"


def test_heating_trigger_with_run_on():
    cfg = replace(CFG, trigger="heating", run_on=10)
    assert want(cfg, heating=True).reason == "heating"
    assert want(cfg, minutes_since_heating=5).reason == "run_on"
    assert want(cfg, minutes_since_heating=10).reason == "idle"
    assert want(cfg).reason == "idle"
    both = replace(cfg, on_minutes=10, every_minutes=30)
    assert want(both, heating=True, clock=15).reason == "interval_off"
    assert want(both, heating=True, clock=5).reason == "heating"


def test_preset_instead_of_speed():
    w = want(replace(CFG, preset="auto", direction=None))
    assert (w.percentage, w.preset) == (30, "auto")
    assert fan_commands(w, False, FULL) == [("turn_on", {"preset_mode": "auto"})]
    assert fan_commands(replace(w, preset="turbo"), False, FULL) == [("turn_on", {"percentage": 30})]


def test_quiet_and_interval_helpers():
    assert not in_quiet(100, 300, 300)
    assert in_quiet(400, 300, 500) and not in_quiet(500, 300, 500)
    assert interval_on(123, 0, 30)


FULL = {"supported_features": 1 | 4 | 8 | 16 | 32, "percentage_step": 1.0, "preset_modes": ["auto"]}
ON = FanWanted(True, "season", 30, None, "reverse")


def test_commands_turn_on_with_speed_and_direction():
    assert fan_commands(ON, False, {**FULL, "direction": "forward"}) == [
        ("turn_on", {"percentage": 30}), ("set_direction", {"direction": "reverse"})]
    assert fan_commands(ON, False, {**FULL, "direction": "reverse"}) == [("turn_on", {"percentage": 30})]


def test_commands_nothing_when_already_there():
    attrs = {**FULL, "percentage": 30, "direction": "reverse"}
    assert fan_commands(ON, True, attrs) == []
    assert fan_commands(FanWanted(False, "window"), False, attrs) == []


def test_commands_rounding_within_one_step():
    attrs = {"supported_features": 1, "percentage_step": 11.11, "percentage": 33}
    assert fan_commands(ON, True, attrs) == []
    assert fan_commands(ON, True, {**attrs, "percentage": 55}) == [("set_percentage", {"percentage": 30})]


def test_commands_only_what_the_fan_supports():
    assert fan_commands(ON, False, {"supported_features": 48}) == [("turn_on", {})]
    assert unsupported(ON, {"supported_features": 1}) == ["direction"]
    preset = FanWanted(True, "season", None, "turbo", None)
    assert fan_commands(preset, False, FULL) == [("turn_on", {})]  # unknown preset, no percentage either
    assert unsupported(preset, FULL) == ["preset"]
    auto = FanWanted(True, "season", None, "auto", None)
    assert fan_commands(auto, True, {**FULL, "preset_mode": "none"}) == [("set_preset_mode", {"preset_mode": "auto"})]


def test_commands_turn_off():
    assert fan_commands(FanWanted(False, "quiet"), True, FULL) == [("turn_off", {})]
