"""What the bike's sensors have in common."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_BIKE_ID, DOMAIN
from .coordinator import AvinoxCoordinator


class AvinoxEntity(CoordinatorEntity[AvinoxCoordinator]):
    """A sensor of the bike. It keeps its last value when no source sends."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AvinoxCoordinator, description: EntityDescription) -> None:
        """Link the sensor to its bike."""
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        bike_id = entry.data[CONF_BIKE_ID]
        self._attr_unique_id = f"{bike_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, bike_id)},
            name=entry.title,
            manufacturer="Avinox",
            model=coordinator.data.info.get("model"),
            serial_number=coordinator.data.info.get("serial"),
        )

    @property
    def available(self) -> bool:
        """Sources send now and then, so there is no "unavailable"."""
        return True
