"""The rides as statistics, so charts per week also have the rides from before the bike was added.

A sensor only has a history from the moment it exists. These statistics are made
from the list of rides instead, each ride in the hour it started. They are
written again as a whole when the list changes: a sum depends on every ride before it.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.unit_conversion import BaseUnitConverter, DistanceConverter, DurationConverter

from .const import DOMAIN
from .model import parse_time

# Field of a ride: the statistic's name and converter, the unit sent, and the metric and US unit shown.
KINDS: dict[str, tuple[str, type[BaseUnitConverter], str, str, str]] = {
    "distance_km": ("distance", DistanceConverter, UnitOfLength.KILOMETERS, UnitOfLength.KILOMETERS, UnitOfLength.MILES),
    "climb_m": ("climb", DistanceConverter, UnitOfLength.METERS, UnitOfLength.METERS, UnitOfLength.FEET),
    "moving_time_s": ("moving_time", DurationConverter, UnitOfTime.SECONDS, UnitOfTime.HOURS, UnitOfTime.HOURS),
}


def statistic_id(entry_id: str, kind: str) -> str:
    """Return the ID. dashboard.js makes the same one."""
    return f"{DOMAIN}:{entry_id.lower()}_{kind}"


def sums(hour_of: list[datetime], rides: list[dict[str, Any]], key: str) -> list[tuple[datetime, float]]:
    """Return the running total of a field, for each hour in which a ride started."""
    hours: defaultdict[datetime, float] = defaultdict(float)
    for hour, ride in zip(hour_of, rides, strict=True):
        hours[hour] += ride.get(key) or 0
    total = 0.0
    out = []
    for hour in sorted(hours):
        total += hours[hour]
        out.append((hour, total))
    return out


@callback
def async_write(hass: HomeAssistant, entry_id: str, title: str, rides: list[dict[str, Any]], clear: bool) -> None:
    """Write the statistics of all rides. With clear, hours that no longer have a ride go."""
    if "recorder" not in hass.config.components:
        return
    if clear:
        async_clear(hass, entry_id)
    hour_of = [parse_time(ride["start"]).replace(minute=0, second=0, microsecond=0) for ride in rides]
    miles = hass.config.units.length_unit == UnitOfLength.MILES
    for key, (kind, converter, sent, metric, us) in KINDS.items():
        unit = us if miles else metric
        convert = converter.converter_factory(sent, unit)
        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"{title} {kind.replace('_', ' ')}",
            source=DOMAIN,
            statistic_id=statistic_id(entry_id, kind),
            unit_class=converter.UNIT_CLASS,
            unit_of_measurement=unit,
        )
        async_add_external_statistics(hass, metadata, [
            StatisticData(start=hour, state=convert(total), sum=convert(total)) for hour, total in sums(hour_of, rides, key)
        ])


@callback
def async_clear(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the bike's statistics."""
    if "recorder" in hass.config.components:
        get_instance(hass).async_clear_statistics([statistic_id(entry_id, kind) for kind, *_ in KINDS.values()])
