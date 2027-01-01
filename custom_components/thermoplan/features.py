"""Optional global features: calendar away, free day and forecast cutoff."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from homeassistant.const import STATE_ON
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .engine.daytype import calendar_matches, workday_sensor_says_holiday

_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _forecast_day(item: dict) -> date | None:
    """Local day of a daily forecast; many services give local midnight in UTC, which is the day before."""
    when = dt_util.parse_datetime(str(item.get("datetime", "")))
    if when is None:
        return None
    return (dt_util.as_local(when) if when.tzinfo else when).date()


class GlobalFeaturesMixin:
    """Part of the Controller; uses its ``hass``, ``data``, ``rooms``, ``runtime`` and ``log``."""

    def _calendar_event(self, entity: str, match: str) -> tuple[bool, datetime | None, str]:
        """Whether the calendar currently has an event with a matching title; returns its end and title."""
        state = self.hass.states.get(entity)
        if state is None or state.state != STATE_ON:
            return False, None, ""
        title = state.attributes.get("message") or ""
        if not calendar_matches(title, match):
            return False, None, title
        end = None
        raw = state.attributes.get("end_time")
        if raw:
            try:
                end = datetime.fromisoformat(str(raw))
            except ValueError:
                end = None
        return True, end, title

    def _update_calendar_away(self, now: datetime) -> None:
        feature = self.data.settings.feature("calendar_away")
        active, end, title = (False, None, "")
        if feature["enabled"] and feature["entity"]:
            active, end, title = self._calendar_event(feature["entity"], feature["match"])
        if active != self.calendar_away:
            self.log(
                f"Away from calendar started ('{title}'" + (f", until {end:%Y-%m-%d %H:%M})" if end else ")")
                if active else "Away from calendar ended"
            )
        self.calendar_away, self.calendar_away_end, self.calendar_away_text = active, end, title

    def _update_free_day(self, now: datetime) -> None:
        settings = self.data.settings
        reasons: list[str] = []
        workday = settings.feature("workday")
        if workday["enabled"] and workday["entity"]:
            state = self.hass.states.get(workday["entity"])
            if state is not None and workday_sensor_says_holiday(
                state.state, state.attributes.get("workdays"), now.weekday()
            ):
                reasons.append(f"workday sensor is off on a working weekday ({workday['entity']})")
        holiday = settings.feature("holiday")
        if holiday["enabled"] and holiday["entity"]:
            state = self.hass.states.get(holiday["entity"])
            if state is not None and state.state == STATE_ON:
                reasons.append(f"holiday sensor is on ({holiday['entity']})")
        calendar = settings.feature("free_calendar")
        if calendar["enabled"] and calendar["entity"]:
            active, _end, title = self._calendar_event(calendar["entity"], calendar["match"])
            if active:
                reasons.append(f"calendar event '{title}'")
        self.free_day = bool(reasons)
        self.free_reason = "; ".join(reasons)
        key = self.free_reason if self.free_day else ""
        if key != self._last_free:
            if self._last_free is not None or self.free_day:
                weekday = settings.feature("free_day")["weekday"]
                self.log(
                    f"Free day: {self.free_reason}; using the blocks of {_DAY_NAMES[int(weekday) % 7]}"
                    if self.free_day
                    else "Free day ended, normal weekday schedule"
                )
            self._last_free = key

    async def _update_forecast(self, now: datetime) -> None:
        feature = self.data.settings.feature("forecast")
        if not (feature["enabled"] and feature["entity"]):
            self.forecast_warm, self.forecast_max = False, None
            return
        if self._forecast_at is None or now - self._forecast_at > timedelta(minutes=30):
            self._forecast_at = now
            try:
                response = await self.hass.services.async_call(
                    "weather", "get_forecasts", {"type": "daily", "entity_id": feature["entity"]},
                    blocking=True, return_response=True,
                )
                items = (response or {}).get(feature["entity"], {}).get("forecast", [])
                today = now.date()
                item = next((i for i in items if _forecast_day(i) == today), items[0] if items else None)
                self.forecast_max = float(item["temperature"]) if item and item.get("temperature") is not None else None
                self._forecast_failed = False
            except (HomeAssistantError, KeyError, TypeError, ValueError) as err:
                if not self._forecast_failed:
                    self.log(f"Forecast unavailable ({feature['entity']}): {err}", level=logging.WARNING)
                self._forecast_failed = True
                self.forecast_max = None
        warm = self.forecast_max is not None and self.forecast_max >= float(feature["max_temp"])
        if warm != self.forecast_warm:
            self.log(
                f"Forecast cutoff: today's maximum {self.forecast_max:g} °C is "
                + (f"at or above {float(feature['max_temp']):g} °C, heating paused" if warm else f"below {float(feature['max_temp']):g} °C, heating allowed")
                if self.forecast_max is not None else "Forecast cutoff ended"
            )
        self.forecast_warm = warm
