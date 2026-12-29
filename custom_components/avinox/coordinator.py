"""Holds one bike's values and tells its sensors when they change."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import history
from .const import CONF_BIKE_ID, DOMAIN
from .model import RIDE_LIST, STATUS, TOTALS, Bike, Message, parse, parse_time

_LOGGER = logging.getLogger(__name__)

CHARGING_MAX_AGE = timedelta(hours=1)
SAVE_DELAY = 10

type AvinoxConfigEntry = ConfigEntry[AvinoxCoordinator]


def store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return where a bike's values are kept between restarts."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}")


class AvinoxCoordinator(DataUpdateCoordinator[Bike]):
    """One bike. Sources call receive; nothing is polled."""

    config_entry: AvinoxConfigEntry

    def __init__(self, hass: HomeAssistant, entry: AvinoxConfigEntry) -> None:
        """Set up without values; async_load reads the saved ones."""
        # The interval only lets "charging" become unknown when no source sends any more.
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=entry.title, update_interval=timedelta(minutes=10)
        )
        self._store = store(hass, entry.entry_id)
        self.data = Bike()
        self._history_written = False
        self.webhooks: set[str] = set()
        """The webhooks that are listened to; see sources.py."""

    async def async_load(self) -> None:
        """Read the values from before the restart."""
        if saved := await self._store.async_load():
            self.async_set_updated_data(Bike.from_dict(saved))

    async def _async_update_data(self) -> Bike:
        return self.data

    async def async_save(self) -> None:
        """Save now, before the entry is unloaded."""
        await self._store.async_save(self.data.as_dict())

    @callback
    def receive(self, data: Any) -> tuple[Message, list[str]]:
        """Take a message from any source. Raises FormatError."""
        message = parse(data, dt_util.utcnow())
        info = dict(self.data.info)
        rides = self.data.value(TOTALS, RIDE_LIST) or []
        taken = self.data.update(message)
        if not taken and self.data.info == info:
            return message, taken
        if self.data.info != info:
            self._update_device()
            self._claim_serial()
        self._write_history(rides)
        self._store.async_delay_save(self.data.as_dict, SAVE_DELAY)
        self.async_set_updated_data(self.data)
        return message, taken

    @callback
    def _write_history(self, before: list[dict[str, Any]]) -> None:
        """Write the rides as statistics when they changed, and once after each start."""
        rides = self.data.value(TOTALS, RIDE_LIST)
        if rides is None:
            if before:
                history.async_clear(self.hass, self.config_entry.entry_id)
            return
        if rides == before and self._history_written:
            return
        gone = {ride["start"] for ride in before} - {ride["start"] for ride in rides}
        history.async_write(self.hass, self.config_entry.entry_id, self.config_entry.title, rides, clear=bool(gone))
        self._history_written = True

    @callback
    def _update_device(self) -> None:
        registry = dr.async_get(self.hass)
        device = registry.async_get_device_by_identifier(
            (DOMAIN, self.config_entry.data[CONF_BIKE_ID]), self.config_entry.entry_id
        )
        if device:
            registry.async_update_device(
                device.id, model=self.data.info.get("model"), serial_number=self.data.info.get("serial")
            )

    @callback
    def _claim_serial(self) -> None:
        """Let a later source find a bike that was added before its serial number was known."""
        serial = self.data.info.get("serial", "").upper()
        entries = self.hass.config_entries
        if serial and not self.config_entry.unique_id and not entries.async_entry_for_domain_unique_id(DOMAIN, serial):
            entries.async_update_entry(self.config_entry, unique_id=serial)

    @property
    def charging(self) -> bool | None:
        """Whether the bike charges. Not known when the last status is old."""
        time = self.data.groups[STATUS].time
        if time is None or dt_util.utcnow() - time > CHARGING_MAX_AGE:
            return None
        return self.data.value(STATUS, "charging")

    @property
    def charging_power(self) -> float | int | None:
        """The charging power, as long as the bike is known to charge."""
        return self.data.value(STATUS, "charging_power_w") if self.charging else None

    @property
    def charging_done_at(self) -> datetime | None:
        """When charging ends. It stays true without new readings, until it has passed."""
        text = self.data.value(STATUS, "charging_done_at")
        time = parse_time(text) if text else None
        return time if time and time > dt_util.utcnow() else None
