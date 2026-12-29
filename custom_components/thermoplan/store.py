"""Persistence of Thermoplan data."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .model import (
    STORE_MINOR_VERSION,
    STORE_VERSION,
    StoreData,
    migrate_store,
    store_from_dict,
    store_to_dict,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

STORAGE_VERSION = 1


class _DataStore(Store[dict]):
    """The main store; converts data written by older store versions."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict
    ) -> dict:
        return migrate_store(old_major_version, old_minor_version, old_data)


class ThermoplanStore:
    """Thin wrapper around the HA store."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict] = _DataStore(
            hass, STORE_VERSION, DOMAIN, minor_version=STORE_MINOR_VERSION
        )

    async def async_load(self) -> StoreData:
        raw = await self._store.async_load()
        return store_from_dict(raw) if raw else StoreData()

    async def async_save(self, data: StoreData) -> None:
        await self._store.async_save(store_to_dict(data))


class RoomStateStore:
    """Running manual changes, open windows and outdoor cutoffs per room, see room_state.py."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.rooms")

    async def async_load(self) -> dict[str, dict]:
        raw = await self._store.async_load()
        rooms = raw.get("rooms") if isinstance(raw, dict) else None
        return rooms if isinstance(rooms, dict) else {}

    def schedule_save(self, rooms: Callable[[], dict[str, dict]]) -> None:
        """Save shortly; Home Assistant also writes it when it shuts down."""
        self._store.async_delay_save(lambda: {"rooms": rooms()}, 5)

    async def async_save(self, rooms: dict[str, dict]) -> None:
        await self._store.async_save({"rooms": rooms})


class LogStore:
    """The Log tab's events, in their own file so the main store stays small."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.log")

    async def async_load(self) -> list[dict]:
        raw = await self._store.async_load()
        return list((raw or {}).get("events", []))

    def schedule_save(self, events: Callable[[], list[dict]]) -> None:
        """Save within a minute; Home Assistant also writes it when it shuts down."""
        self._store.async_delay_save(lambda: {"events": events()}, 60)

    async def async_save(self, events: list[dict]) -> None:
        await self._store.async_save({"events": events})
