"""What is known about one bike, whoever sent it.

This module does not use Home Assistant, so a source that reads the bike itself
can use it the same way as the webhook. The format is in docs/FORMAT.md.

There are three groups of values, each with its own time: the bike's ``status``,
the ``last_ride`` and the ``totals`` of all rides. Several sources can send the same bike, so a group older
than the one already held is left out instead of taking values back in time.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import math
from typing import Any

FORMAT = 1

STATUS = "status"
LAST_RIDE = "last_ride"
TOTALS = "totals"

MODES = ("off", "eco", "trail", "turbo", "auto", "boost")
RANGE_MODES = ("eco", "trail", "turbo", "auto")

ONLY_WHILE_CHARGING = ("charging_power_w", "charging_done_at")

MAX_TEXT = 100
EARLIEST = datetime(2000, 1, 1, tzinfo=UTC)
MAX_AHEAD = timedelta(days=1)
"""A sender's clock may be this far ahead. Later times would block every other source."""


class FormatError(ValueError):
    """The message does not follow the format; the text says where."""


def _number(low: float, high: float) -> Callable[[Any], float | int]:
    def check(value: Any) -> float | int:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise FormatError("is not a number")
        if not math.isfinite(value) or not low <= value <= high:
            raise FormatError(f"is not between {low:g} and {high:g}")
        return value

    return check


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise FormatError("is not true or false")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT:
        raise FormatError(f"is not text of 1 to {MAX_TEXT} characters")
    return value.strip()


def parse_time(value: Any) -> datetime:
    """Return an ISO 8601 time with its offset as UTC."""
    if not isinstance(value, str):
        raise FormatError("is not a time like 2026-05-01T12:00:00+00:00")
    try:
        time = datetime.fromisoformat(value)
        if time.tzinfo is None:
            raise FormatError("has no time zone")
        time = time.astimezone(UTC)
    except FormatError:
        raise
    except (ValueError, OverflowError) as err:
        raise FormatError("is not a time like 2026-05-01T12:00:00+00:00") from err
    if time < EARLIEST:
        raise FormatError(f"is before {EARLIEST.year}")
    return time


def _time_text(value: Any) -> str:
    """Values are kept as JSON, so a time stays text."""
    return parse_time(value).isoformat()


_PERCENT = _number(0, 100)
_KM = _number(0, 1_000_000)
_WATT = _number(0, 5_000)
_METERS = _number(0, 10_000_000)
_SECONDS = _number(0, 1_000_000_000)
_KMH = _number(0, 200)

RIDE_LIST = "ride_list"
MAX_RIDES = 10_000
_RIDE_FIELDS = {"start": _time_text, "distance_km": _KM, "climb_m": _METERS, "moving_time_s": _SECONDS}


def _ride_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > MAX_RIDES:
        raise FormatError(f"is not a list of at most {MAX_RIDES} rides")
    rides = []
    for n, ride in enumerate(value):
        if not isinstance(ride, dict) or "start" not in ride:
            raise FormatError(f"[{n}] is not a ride with a start")
        rides.append({k: _checked(f"[{n}].{k}", check, ride[k]) for k, check in _RIDE_FIELDS.items() if ride.get(k) is not None or k == "start"})
    return sorted(rides, key=lambda ride: ride["start"])


FIELDS: dict[str, dict[str, Callable[[Any], Any]]] = {
    STATUS: {
        "battery_pct": _PERCENT,
        "charging": _flag,
        "charge_limit_pct": _PERCENT,
        "battery_health_pct": _PERCENT,
        "charge_cycles": _number(0, 100_000),
        "odometer_km": _KM,
        "charging_power_w": _WATT,
        "charging_done_at": _time_text,
        **{f"range_{mode}_km": _number(0, 1_000) for mode in RANGE_MODES},
    },
    LAST_RIDE: {
        "distance_km": _KM,
        "moving_time_s": _SECONDS,
        "climb_m": _METERS,
        "battery_used_pct": _number(0, 1_000),
        "avg_heart_rate": _number(0, 300),
        "avg_pedaling_power_w": _WATT,
        "avg_motor_power_w": _WATT,
        "avg_speed_kmh": _KMH,
        "max_speed_kmh": _KMH,
        "avg_cadence": _number(0, 300),
        "max_heart_rate": _number(0, 300),
        "max_pedaling_power_w": _WATT,
        "max_motor_power_w": _WATT,
        "pedaling_energy_kj": _number(0, 1_000_000),
        **{f"time_{mode}_s": _SECONDS for mode in MODES},
    },
    TOTALS: {
        "rides": _number(0, 1_000_000),
        "distance_km": _KM,
        "climb_m": _number(0, 1_000_000_000),
        "moving_time_s": _SECONDS,
        RIDE_LIST: _ride_list,
    },
}

TIME_KEY = {STATUS: "at", LAST_RIDE: "start", TOTALS: "at"}


@dataclass
class Group:
    """Values that belong to one time."""

    time: datetime | None = None
    values: dict[str, Any] = field(default_factory=dict)


@dataclass
class Message:
    """A checked message."""

    groups: dict[str, Group]
    bike: dict[str, str]
    unknown: list[str]


def parse(data: Any, now: datetime) -> Message:
    """Check a message. Fields this version does not know are listed, not refused."""
    if not isinstance(data, dict):
        raise FormatError("The message is not a JSON object")
    if data.get("format") != FORMAT or isinstance(data["format"], bool):
        raise FormatError(f"format is not {FORMAT}")
    unknown = [k for k in data if k not in {"format", "bike", *FIELDS}]

    bike: dict[str, str] = {}
    for key, value in _object(data, "bike").items():
        if key not in ("serial", "model"):
            unknown.append(f"bike.{key}")
        elif value is not None:
            bike[key] = _checked(f"bike.{key}", _text, value)

    groups: dict[str, Group] = {}
    for name, fields in FIELDS.items():
        if data.get(name) is None:
            continue
        group = Group()
        for key, value in _object(data, name).items():
            path = f"{name}.{key}"
            if key == TIME_KEY[name]:
                group.time = _checked(path, parse_time, value)
            elif key not in fields:
                unknown.append(path)
            else:
                group.values[key] = None if value is None else _checked(path, fields[key], value)
        if group.time is None:
            raise FormatError(f"{name}.{TIME_KEY[name]} is missing")
        if group.time > now + MAX_AHEAD:
            raise FormatError(f"{name}.{TIME_KEY[name]} is in the future")
        for n, ride in enumerate(group.values.get(RIDE_LIST) or []):
            if parse_time(ride["start"]) > now + MAX_AHEAD:
                raise FormatError(f"{name}.{RIDE_LIST} [{n}].start is in the future")
        groups[name] = group
    return Message(groups, bike, unknown)


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise FormatError(f"{key} is not an object")
    return value


def _checked(path: str, check: Callable[[Any], Any], value: Any) -> Any:
    try:
        return check(value)
    except FormatError as err:
        raise FormatError(f"{path} {err}") from err


class Bike:
    """The newest values of one bike."""

    def __init__(self) -> None:
        """Start without any values."""
        self.groups: dict[str, Group] = {name: Group() for name in FIELDS}
        self.info: dict[str, str] = {}

    def update(self, message: Message) -> list[str]:
        """Take over what is not older than the values held. Returns the groups taken.

        A field missing from the status keeps its value: sources do not all know the
        same. A field that is null becomes unknown. A new last ride starts empty.
        """
        taken = []
        self.info |= message.bike
        for name, new in message.groups.items():
            held = self.groups[name]
            assert new.time is not None
            if held.time is not None and new.time < held.time:
                continue
            if name == LAST_RIDE and new.time != held.time:
                values = new.values
            else:
                values = held.values | new.values
            if name == STATUS and values.get("charging") is not True:
                values = {k: v for k, v in values.items() if k not in ONLY_WHILE_CHARGING}
            self.groups[name] = Group(new.time, {k: v for k, v in values.items() if v is not None})
            taken.append(name)
        return taken

    def value(self, group: str, key: str) -> Any:
        """Return a value, or the group's time for its time key. None when not known."""
        held = self.groups[group]
        return held.time if key == TIME_KEY[group] else held.values.get(key)

    def as_dict(self) -> dict[str, Any]:
        """Return everything as JSON, to be read back by from_dict."""
        return {
            "info": self.info,
            **{
                name: {"time": g.time.isoformat(), "values": g.values}
                for name, g in self.groups.items()
                if g.time is not None
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bike:
        """Return the bike that as_dict wrote."""
        bike = cls()
        bike.info = dict(data.get("info", {}))
        for name in FIELDS:
            if name in data:
                bike.groups[name] = Group(parse_time(data[name]["time"]), dict(data[name]["values"]))
        return bike
