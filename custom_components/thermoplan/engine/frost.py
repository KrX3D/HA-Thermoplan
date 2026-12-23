"""Frost protection: when a cold room has to be heated although it should be off."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

FROST_START = timedelta(minutes=10)  # below the minimum this long before anything happens
FROST_MIN_RUN = timedelta(minutes=30)  # radiator thermostats warm up faster than the room
FROST_RELEASE = 0.5  # °C above the minimum at which heating may stop
FROST_RAISE = 1.0  # °C above the minimum the room is heated to
FROST_REPORT = timedelta(hours=12)  # one warning per cold spell, not one per heating cycle


@dataclass
class FrostGuard:
    """Follows the readings of one room."""

    active: bool = False  # the room is too cold (confirmed), whether or not it can be heated
    reading: float | None = None  # last known reading
    below_since: datetime | None = None
    heating_since: datetime | None = None
    last_cold: datetime | None = None  # last confirmed reading below the minimum

    def update(self, now: datetime, reading: float | None, minimum: float, *, can_heat: bool) -> bool:
        """Take a reading and return whether the room is too cold.

        ``can_heat``: frost protection would heat now (no open window, no higher target). Without a
        reading the state is kept, but a start is never confirmed.
        """
        if reading is None:
            self.below_since = None
        else:
            self.reading = reading
            if reading < minimum:
                self.below_since = self.below_since or now
                if now - self.below_since >= FROST_START:
                    self.active = True
                if self.active:
                    self.last_cold = now
            else:
                self.below_since = None
                ran = self.heating_since is None or now - self.heating_since >= FROST_MIN_RUN
                if reading >= minimum + FROST_RELEASE and ran:
                    self.active = False
        self.heating_since = (self.heating_since or now) if self.active and can_heat else None
        return self.active

    def report(self, now: datetime) -> bool:
        """Whether the cold spell is still worth a warning."""
        return self.active or (self.last_cold is not None and now - self.last_cold < FROST_REPORT)
