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


from custom_components.thermoplan.engine.cause import bt_demand, bt_not_followed, trv_follows

TRV = "climate.000a1f298c22ae"


def test_bt_demand_from_calibration_balance():
    # live shape (Better Thermostat 2.x): JSON string
    assert bt_demand({"calibration_balance": '{"climate.000a1f298c22ae": {"valve%": 100}}'}, TRV, 20) == 100
    assert bt_demand({"calibration_balance": {TRV: {"valve%": "35"}}}, TRV, 20) == 35
    assert bt_demand({"calibration_balance": {"climate.other": {"valve%": 100}}}, TRV, 20) is None
    # listed without a valve % (e.g. the recorder keeps only calibrator_health): unknown, even while heating
    listed = {"calibrator_health": {TRV: "healthy"}, "hvac_action": "heating", "temperature": 22}
    assert bt_demand(listed, TRV, 20) is None


def test_bt_demand_fallback_and_broken_data():
    heating = {"hvac_action": "heating", "temperature": 22, "calibration_balance": "{broken"}
    assert bt_demand(heating, TRV, 20.5) == 100
    assert bt_demand(heating, TRV, 21.5) is None  # target less than 1 °C above the room
    assert bt_demand({"hvac_action": "idle", "temperature": 22}, TRV, 18) is None
    assert bt_demand({}, TRV, None) is None


def test_case_from_2026_12_03_is_not_followed():
    # PID asked for 100 %, the TRV only got the room target, measured the radiator's heat, valve half open
    bt = {"calibration_balance": {TRV: {"valve%": 100}}}
    real = {"temperature": 22, "current_temperature": 23.5, "level": 0.4, "hvac_action": "heating"}
    assert bt_not_followed(bt, TRV, real, 20.5) == 100


def test_working_modes_follow():
    assert trv_follows({"temperature": 30.5, "current_temperature": 20, "level": 0.1})  # optimal: setpoint as valve
    assert trv_follows({"temperature": 22, "current_temperature": 23, "level": 0.9})  # valve open
    assert trv_follows({"temperature": 25, "current_temperature": 21})  # target based calibration
    assert trv_follows({"hvac_action": "heating"})  # no valve reported
    assert not trv_follows({"hvac_action": "heating", "level": 0.2})  # the valve says otherwise
    assert not trv_follows({})


def test_low_demand_is_no_problem():
    bt = {"calibration_balance": {TRV: {"valve%": 60}}}
    assert bt_not_followed(bt, TRV, {"temperature": 10, "current_temperature": 21, "level": 0}, 20) is None
