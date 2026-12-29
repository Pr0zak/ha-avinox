"""The bike's and the last ride's values."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfLength,
    UnitOfPower,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AvinoxConfigEntry
from .entity import AvinoxEntity
from .model import LAST_RIDE, STATUS

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AvinoxSensorDescription(SensorEntityDescription):
    """A sensor and the field of the format it shows."""

    group: str
    value_key: str


def _sensor(group: str, value_key: str, key: str | None = None, **kwargs) -> AvinoxSensorDescription:
    key = key or value_key
    return AvinoxSensorDescription(key=key, translation_key=key, group=group, value_key=value_key, **kwargs)


SENSORS = (
    _sensor(STATUS, "battery_pct", "battery", device_class=SensorDeviceClass.BATTERY,
            native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT),
    _sensor(STATUS, "at", "last_reading", device_class=SensorDeviceClass.TIMESTAMP,
            entity_category=EntityCategory.DIAGNOSTIC),
    _sensor(STATUS, "charge_limit_pct", "charge_limit", native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.DIAGNOSTIC),
    _sensor(STATUS, "battery_health_pct", "battery_health", native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.DIAGNOSTIC),
    _sensor(STATUS, "charge_cycles", state_class=SensorStateClass.TOTAL_INCREASING,
            entity_category=EntityCategory.DIAGNOSTIC),
    _sensor(STATUS, "odometer_km", "odometer", device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=UnitOfLength.KILOMETERS, state_class=SensorStateClass.TOTAL_INCREASING,
            suggested_display_precision=1),
    _sensor(LAST_RIDE, "start", "ride_start", device_class=SensorDeviceClass.TIMESTAMP),
    _sensor(LAST_RIDE, "distance_km", "ride_distance", device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=UnitOfLength.KILOMETERS, suggested_display_precision=1),
    _sensor(LAST_RIDE, "moving_time_s", "ride_moving_time", device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS, suggested_unit_of_measurement=UnitOfTime.MINUTES,
            suggested_display_precision=0),
    _sensor(LAST_RIDE, "climb_m", "ride_climb", device_class=SensorDeviceClass.DISTANCE,
            native_unit_of_measurement=UnitOfLength.METERS, suggested_display_precision=0),
    _sensor(LAST_RIDE, "battery_used_pct", "ride_battery_used", native_unit_of_measurement=PERCENTAGE),
    _sensor(LAST_RIDE, "avg_heart_rate", "ride_heart_rate", native_unit_of_measurement="bpm"),
    _sensor(LAST_RIDE, "avg_pedaling_power_w", "ride_pedaling_power", device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.WATT, suggested_display_precision=0),
    _sensor(LAST_RIDE, "avg_motor_power_w", "ride_motor_power", device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.WATT, suggested_display_precision=0),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: AvinoxConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors."""
    async_add_entities(AvinoxSensor(entry.runtime_data, d) for d in SENSORS)


class AvinoxSensor(AvinoxEntity, SensorEntity):
    """One value of the bike."""

    entity_description: AvinoxSensorDescription

    @property
    def native_value(self) -> float | int | datetime | None:
        """The value, or None when no source has sent it."""
        d = self.entity_description
        return self.coordinator.data.value(d.group, d.value_key)
