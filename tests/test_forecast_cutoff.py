"""Forecast cutoff: which day of the daily forecast counts as today (skipped without HA installed)."""

import pytest

pytest.importorskip("homeassistant")

from homeassistant.core import SupportsResponse  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.thermoplan.const import DOMAIN  # noqa: E402
from custom_components.thermoplan.model import StoreData, store_to_dict  # noqa: E402

WEATHER = "weather.home"


async def _forecast_max(hass, hass_storage, *days) -> float | None:
    """Today's maximum Thermoplan takes from the forecast ``days`` (datetime text, temperature)."""
    await hass.config.async_set_time_zone("Europe/Berlin")

    async def get_forecasts(call):
        return {WEATHER: {"forecast": [{"datetime": day, "temperature": temp} for day, temp in days]}}

    hass.services.async_register("weather", "get_forecasts", get_forecasts, supports_response=SupportsResponse.ONLY)
    data = StoreData(profiles=["Home"])
    data.settings.features["forecast"] = {"enabled": True, "entity": WEATHER, "max_temp": 18.0}
    hass_storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": store_to_dict(data)}
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.forecast_max


@pytest.mark.parametrize("days", [
    pytest.param(["2026-04-14T22:00:00+00:00", "2026-04-15T22:00:00+00:00"], id="local midnight in UTC"),
    pytest.param(["2026-04-15T00:00:00+02:00", "2026-04-16T00:00:00+02:00"], id="local midnight"),
    pytest.param(["2026-04-15T10:00:00+00:00", "2026-04-16T10:00:00+00:00"], id="noon in UTC"),
    pytest.param(["2026-04-15T00:00:00", "2026-04-16T00:00:00"], id="no time zone"),
    pytest.param(["2026-04-15", "2026-04-16"], id="date only"),
])
async def test_todays_maximum_by_local_date(hass, hass_storage, freezer, days):
    freezer.move_to("2026-04-15T10:00:00+00:00")
    # Yesterday is still listed, so taking the first entry would be wrong too
    yesterday = days[0].replace("-15", "-14") if "-15" in days[0] else days[0].replace("-14", "-13")
    listed = list(zip([yesterday, *days], [5.0, 20.0, 12.0], strict=True))
    assert await _forecast_max(hass, hass_storage, *listed) == 20.0


async def test_just_after_local_midnight(hass, hass_storage, freezer):
    freezer.move_to("2026-04-14T22:30:00+00:00")  # 00:30 on the 15th in Berlin
    days = [("2026-04-13T22:00:00+00:00", 5.0), ("2026-04-14T22:00:00+00:00", 20.0), ("2026-04-15T22:00:00+00:00", 12.0)]
    assert await _forecast_max(hass, hass_storage, *days) == 20.0
