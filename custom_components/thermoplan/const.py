"""Constants for Thermoplan."""

DOMAIN = "thermoplan"

PLATFORMS = ["binary_sensor", "button", "date", "number", "select", "sensor"]
SUBENTRY_ROOM = "room"
PANEL_URL = "/thermoplan"

# Safe range for hold/boost targets; each thermostat's own min_temp/max_temp narrows it further.
HOLD_MIN_TEMP = 4.5
HOLD_MAX_TEMP = 30.0
HOLD_MAX_OFFSET = 10.0
