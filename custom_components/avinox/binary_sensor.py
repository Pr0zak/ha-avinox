"""Whether the bike is charging."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AvinoxConfigEntry
from .entity import AvinoxEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: AvinoxConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the charging sensor."""
    async_add_entities([AvinoxCharging(
        entry.runtime_data,
        BinarySensorEntityDescription(key="charging", translation_key="charging", device_class=BinarySensorDeviceClass.BATTERY_CHARGING),
    )])


class AvinoxCharging(AvinoxEntity, BinarySensorEntity):
    """Unknown when the last status is old."""

    @property
    def is_on(self) -> bool | None:
        """Whether the bike is charging."""
        return self.coordinator.charging
