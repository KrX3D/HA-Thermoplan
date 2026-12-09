from custom_components.thermoplan.engine.cause import unreached_cause, valve_opening


def test_valve_opening_scales():
    assert valve_opening({"level": 0.35, "valve": 4}) == 0.35  # Homematic IP: level 0..1, valve is something else
    assert valve_opening({"valve_position": 40}) == 0.4
    assert valve_opening({"pi_heating_demand": 100}) == 1.0
    assert valve_opening({"temperature": 21}) is None
    assert valve_opening({"level": "unknown"}) is None


def test_uncalibrated_better_thermostat():
    # the case found by hand: TRV setpoint = target, it measures the radiator's heat, valve barely open
    hints = unreached_cause(21, 18.5, real={"temperature": 21, "current_temperature": 21.2, "level": 0.35})
    assert hints[0] == ("cause_valve", {"valve": (35.0, ".0f")})
    assert hints[1] == ("cause_setpoint_same", {"setpoint": (21.0, "g")})
    assert hints[2] == ("cause_device_warm", {"reading": (21.2, "g")})


def test_fully_open_valve_points_at_the_radiator():
    hints = unreached_cause(21, 18, real={"temperature": 21, "current_temperature": 18.5, "level": 1})
    assert hints == [("cause_valve_full", {"valve": (100.0, ".0f")})]


def test_setpoint_below_target():
    hints = unreached_cause(21, 18, real={"temperature": 19})
    assert hints == [("cause_setpoint_low", {"setpoint": (19.0, "g")})]


def test_calibrated_setpoint_says_nothing():
    assert unreached_cause(21, 18, real={"temperature": 24, "current_temperature": 19}) == []


def test_bt_valve_control_ignores_the_setpoint():
    hints = unreached_cause(21, 18, real={"temperature": 21, "current_temperature": 22, "level": 0.2}, bt_valve_control=True)
    assert hints == [("cause_valve", {"valve": (20.0, ".0f")})]


def test_room_thermostat_idle_without_real_device():
    assert unreached_cause(21, 18, room_action="idle") == [("cause_idle", {})]
    assert unreached_cause(21, 18, room_action="heating") == []
    assert unreached_cause(21, 18) == []
