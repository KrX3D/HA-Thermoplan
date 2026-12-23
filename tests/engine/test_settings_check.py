"""Settings are checked before they are saved."""

import pytest

from custom_components.thermoplan.model import FEATURE_DEFAULTS, check_settings, settings_from_dict


@pytest.mark.parametrize("raw", [
    {},
    {"season_start": [2, 29], "season_end": [12, 31], "away_reset_time": "06:30:00"},
    {"notify_service": "notify.mobile_app_pixel_9"},
    {"features": FEATURE_DEFAULTS},
    {"features": {"frost": {"enabled": True, "min_temp": 5}}},
    {"features": {"forecast": {"entity": "weather.home", "max_temp": 18}, "newer_feature": {"x": "y"}, "log": {"new": "z"}}},
    {"cutoff": {"enabled": True, "outdoor_sensor": "sensor.out", "threshold": 17.5, "offset": 1}},
])
def test_valid(raw):
    check_settings(settings_from_dict(raw))


@pytest.mark.parametrize(("raw", "name"), [
    ({"season_start": [13, 45]}, "season_start"),
    ({"season_end": ["a", "b"]}, "season_end"),
    ({"away_reset_time": "zz"}, "away_reset_time"),
    ({"away_reset_time": 13}, "away_reset_time"),
    ({"notify_service": 5}, "notify_service"),
    ({"notify_service": "homeassistant.stop"}, "notify_service"),
    ({"features": {"log": {"days": "x"}}}, "log.days"),
    ({"features": {"learning": {"min_samples": None}}}, "learning.min_samples"),
    ({"features": {"boost": {"offset": float("nan")}}}, "boost.offset"),
    ({"features": {"forecast": {"entity": 5}}}, "forecast.entity"),
    ({"features": {"frost": {"min_temp": 4.9}}}, "frost.min_temp"),
    ({"features": {"frost": {"min_temp": 15.5}}}, "frost.min_temp"),
    ({"features": {"frost": {"min_temp": "x"}}}, "frost.min_temp"),
    ({"cutoff": {"off_after_minutes": "x"}}, "cutoff.off_after_minutes"),
    ({"cutoff": {"threshold": "warm"}}, "cutoff.threshold"),
])
def test_invalid(raw, name):
    with pytest.raises(ValueError, match=name):
        check_settings(settings_from_dict(raw))
