"""The bike's and the last ride's values."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPower,
    UnitOfSpeed,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AvinoxConfigEntry, AvinoxCoordinator
from .entity import AvinoxEntity
from .model import LAST_RIDE, MODES, RANGE_MODES, STATUS, TOTALS

PARALLEL_UPDATES = 0

MIN_KM_FOR_BATTERY_USE = 0.5
"""On a shorter ride one percent more or less changes the battery use per distance too much."""
KM_PER_MILE = 1.609344


@dataclass(frozen=True, kw_only=True)
class AvinoxSensorDescription(SensorEntityDescription):
    """A sensor and the field of the format it shows."""

    group: str
    value_key: str
    value_fn: Callable[[AvinoxCoordinator], Any] | None = None
    """For a value that is not simply a field."""


def _sensor(group: str, value_key: str, key: str | None = None, **kwargs) -> AvinoxSensorDescription:
    key = key or value_key
    return AvinoxSensorDescription(key=key, translation_key=key, group=group, value_key=value_key, **kwargs)


def _distance(group: str, value_key: str, key: str, **kwargs) -> AvinoxSensorDescription:
    return _sensor(group, value_key, key, device_class=SensorDeviceClass.DISTANCE,
                   **{"native_unit_of_measurement": UnitOfLength.KILOMETERS, "suggested_display_precision": 1} | kwargs)


def _climb(group: str, key: str, **kwargs) -> AvinoxSensorDescription:
    return _distance(group, "climb_m", key, native_unit_of_measurement=UnitOfLength.METERS,
                     suggested_display_precision=0, **kwargs)


def _duration(group: str, value_key: str, key: str, unit: UnitOfTime = UnitOfTime.MINUTES, **kwargs) -> AvinoxSensorDescription:
    return _sensor(group, value_key, key, device_class=SensorDeviceClass.DURATION,
                   native_unit_of_measurement=UnitOfTime.SECONDS, suggested_unit_of_measurement=unit,
                   **{"suggested_display_precision": 0} | kwargs)


def _power(group: str, value_key: str, key: str, **kwargs) -> AvinoxSensorDescription:
    return _sensor(group, value_key, key, device_class=SensorDeviceClass.POWER,
                   native_unit_of_measurement=UnitOfPower.WATT, suggested_display_precision=0, **kwargs)


def _speed(value_key: str, key: str) -> AvinoxSensorDescription:
    return _sensor(LAST_RIDE, value_key, key, device_class=SensorDeviceClass.SPEED,
                   native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR, suggested_display_precision=1)


# The totals can go down when a ride is deleted, so they are not "total increasing":
# that would count everything again after a deletion.
_TOTAL = SensorStateClass.TOTAL
_DIAGNOSTIC = EntityCategory.DIAGNOSTIC

SENSORS = (
    _sensor(STATUS, "battery_pct", "battery", device_class=SensorDeviceClass.BATTERY,
            native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT),
    *(_distance(STATUS, f"range_{mode}_km", f"range_{mode}", suggested_display_precision=0) for mode in RANGE_MODES),
    _power(STATUS, "charging_power_w", "charging_power", state_class=SensorStateClass.MEASUREMENT,
           value_fn=lambda c: c.charging_power),
    _sensor(STATUS, "charging_done_at", "charging_done", device_class=SensorDeviceClass.TIMESTAMP,
            value_fn=lambda c: c.charging_done_at),
    _sensor(STATUS, "at", "last_reading", device_class=SensorDeviceClass.TIMESTAMP, entity_category=_DIAGNOSTIC),
    _sensor(STATUS, "charge_limit_pct", "charge_limit", native_unit_of_measurement=PERCENTAGE,
            entity_category=_DIAGNOSTIC),
    _sensor(STATUS, "battery_health_pct", "battery_health", native_unit_of_measurement=PERCENTAGE,
            entity_category=_DIAGNOSTIC),
    _sensor(STATUS, "charge_cycles", state_class=SensorStateClass.TOTAL_INCREASING, entity_category=_DIAGNOSTIC),
    _distance(STATUS, "odometer_km", "odometer", state_class=SensorStateClass.TOTAL_INCREASING),
    _sensor(LAST_RIDE, "start", "ride_start", device_class=SensorDeviceClass.TIMESTAMP),
    _distance(LAST_RIDE, "distance_km", "ride_distance"),
    _duration(LAST_RIDE, "moving_time_s", "ride_moving_time"),
    _climb(LAST_RIDE, "ride_climb"),
    _speed("avg_speed_kmh", "ride_avg_speed"),
    _speed("max_speed_kmh", "ride_top_speed"),
    _sensor(LAST_RIDE, "battery_used_pct", "ride_battery_used", native_unit_of_measurement=PERCENTAGE),
    _sensor(LAST_RIDE, "avg_heart_rate", "ride_heart_rate", native_unit_of_measurement="bpm"),
    _sensor(LAST_RIDE, "max_heart_rate", "ride_max_heart_rate", native_unit_of_measurement="bpm"),
    _sensor(LAST_RIDE, "avg_cadence", "ride_cadence", native_unit_of_measurement="rpm"),
    _power(LAST_RIDE, "avg_pedaling_power_w", "ride_pedaling_power"),
    _power(LAST_RIDE, "max_pedaling_power_w", "ride_max_pedaling_power"),
    _power(LAST_RIDE, "avg_motor_power_w", "ride_motor_power"),
    _power(LAST_RIDE, "max_motor_power_w", "ride_max_motor_power"),
    _sensor(LAST_RIDE, "pedaling_energy_kj", "ride_pedaling_energy", device_class=SensorDeviceClass.ENERGY,
            native_unit_of_measurement=UnitOfEnergy.KILO_JOULE, suggested_display_precision=0),
    *(_duration(LAST_RIDE, f"time_{mode}_s", f"ride_time_{mode}") for mode in MODES),
    _sensor(TOTALS, "rides", "total_rides", state_class=_TOTAL),
    _distance(TOTALS, "distance_km", "total_distance", state_class=_TOTAL),
    _climb(TOTALS, "total_climb", state_class=_TOTAL),
    _duration(TOTALS, "moving_time_s", "total_moving_time", UnitOfTime.HOURS, state_class=_TOTAL,
              suggested_display_precision=1),
)


def _battery_per_distance(miles: bool) -> AvinoxSensorDescription:
    """Home Assistant does not convert this unit, so it follows the unit system here."""

    def value(coordinator: AvinoxCoordinator) -> float | None:
        used = coordinator.data.value(LAST_RIDE, "battery_used_pct")
        km = coordinator.data.value(LAST_RIDE, "distance_km")
        if used is None or km is None or km < MIN_KM_FOR_BATTERY_USE:
            return None
        return round(used / km * (KM_PER_MILE if miles else 1), 2)

    return _sensor(LAST_RIDE, "battery_used_pct", "ride_battery_per_distance",
                   native_unit_of_measurement="%/mi" if miles else "%/km", value_fn=value)


async def async_setup_entry(
    hass: HomeAssistant, entry: AvinoxConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors."""
    miles = hass.config.units.length_unit == UnitOfLength.MILES
    async_add_entities(
        AvinoxSensor(entry.runtime_data, d) for d in (*SENSORS, _battery_per_distance(miles))
    )


class AvinoxSensor(AvinoxEntity, SensorEntity):
    """One value of the bike."""

    entity_description: AvinoxSensorDescription

    @property
    def native_value(self) -> float | int | datetime | None:
        """The value, or None when no source has sent it."""
        d = self.entity_description
        if d.value_fn:
            return d.value_fn(self.coordinator)
        return self.coordinator.data.value(d.group, d.value_key)
