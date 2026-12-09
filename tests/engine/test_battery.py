"""Low battery detection."""

from custom_components.thermoplan.engine.battery import low_from_attributes, low_from_entity


def low(attrs):
    return low_from_attributes(attrs, 20, 2.4)


def test_homematic_voltage_and_text():
    # Homematic IP thermostat (the Kueche case): battery text + voltage of 2 x AA
    assert low({"battery": "High", "voltage": 3}) is None
    assert low({"battery": "High", "voltage": 2.1}) == "2.1 V"
    assert low({"battery": "Low", "voltage": 2.6}) == "low"


def test_percent_attributes():
    assert low({"battery": 83}) is None
    assert low({"battery": "15"}) == "15 %"
    assert low({"battery_level": 20}) == "20 %"
    assert low({"battery_level": 21}) is None


def test_flags():
    assert low({"low_battery": True}) == "low"
    assert low({"lowbat": "on"}) == "low"
    assert low({"low_battery": False, "battery_level": 90}) is None


def test_ignored_values():
    # mains voltage, no reading, bools and unrelated texts are not a low battery
    assert low({"voltage": 230}) is None
    assert low({"voltage": 0}) is None
    assert low({"battery": True}) is None
    assert low({"battery": "ok"}) is None
    assert low({}) is None


def test_entities():
    assert low_from_entity("sensor", "battery", "12", "%", 20, 2.4) == "12 %"
    assert low_from_entity("sensor", "battery", "55", "%", 20, 2.4) is None
    assert low_from_entity("binary_sensor", "battery", "on", None, 20, 2.4) == "low"
    assert low_from_entity("binary_sensor", "battery", "off", None, 20, 2.4) is None
    assert low_from_entity("sensor", "voltage", "2.1", "V", 20, 2.4) == "2.1 V"
    assert low_from_entity("sensor", "voltage", "2100", "mV", 20, 2.4) is None
    assert low_from_entity("sensor", "temperature", "2", "°C", 20, 2.4) is None
    assert low_from_entity("binary_sensor", "window", "on", None, 20, 2.4) is None
