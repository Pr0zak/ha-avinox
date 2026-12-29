import asyncio
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import re

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import list_statistic_ids, statistics_during_period
from homeassistant.config_entries import SOURCE_USER, ConfigEntryDisabler
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.helpers import device_registry as dr
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.avinox.sensor import SENSORS
from custom_components.avinox.history import statistic_id
from custom_components.avinox.model import Bike, FormatError, parse

NOW = datetime(2026, 5, 2, tzinfo=UTC)


def msg(at="2026-05-01T12:00:00+00:00", ride=None, **status):
    m = {"format": 1, "status": {"at": at, **status}}
    return m | ({"last_ride": ride} if ride else {})


@pytest.mark.parametrize(("data", "error"), [
    ([], "not a JSON object"),
    ({}, "format is not 1"),
    ({"format": 2}, "format is not 1"),
    ({"format": 1, "status": {"battery_pct": 5}}, "status.at is missing"),
    (msg(at="2026-05-01T12:00:00"), "status.at has no time zone"),
    (msg(at="yesterday"), "status.at is not a time"),
    (msg(at="2027-05-01T12:00:00Z"), "status.at is in the future"),
    (msg(at="0001-01-01T00:00:00+05:00"), "status.at is not a time"),
    (msg(at="1980-01-01T00:00:00Z"), "status.at is before 2000"),
    (msg() | {"format": True}, "format is not 1"),
    (msg(battery_pct=101), "status.battery_pct is not between 0 and 100"),
    (msg(battery_pct=True), "status.battery_pct is not a number"),
    (msg(battery_pct=float("nan")), "status.battery_pct is not between"),
    (msg(charging=1), "status.charging is not true or false"),
    ({"format": 1, "status": 5}, "status is not an object"),
    ({"format": 1, "bike": {"serial": ""}}, "bike.serial is not text"),
])
def test_refused(data, error):
    with pytest.raises(FormatError, match=error):
        parse(data, NOW)


def test_unknown_fields_are_listed():
    m = parse(msg(battery_pct=5, mood="good") | {"extra": 1, "bike": {"color": "red"}}, NOW)
    assert m.unknown == ["extra", "bike.color", "status.mood"]


def test_older_values_are_left_out_and_missing_ones_kept():
    bike = Bike()
    assert bike.update(parse(msg(battery_pct=50, odometer_km=100), NOW)) == ["status"]
    assert bike.update(parse(msg(at="2026-05-01T11:00:00Z", battery_pct=90), NOW)) == []
    assert bike.value("status", "battery_pct") == 50
    bike.update(parse(msg(at="2026-05-01T13:00:00Z", battery_pct=40), NOW))
    assert (bike.value("status", "battery_pct"), bike.value("status", "odometer_km")) == (40, 100)
    bike.update(parse(msg(at="2026-05-01T14:00:00Z", odometer_km=None), NOW))
    assert bike.value("status", "odometer_km") is None
    assert bike.value("status", "battery_pct") == 40


def test_a_new_ride_starts_empty():
    bike = Bike()
    bike.update(parse(msg(ride={"start": "2026-05-01T08:00:00Z", "distance_km": 10, "avg_heart_rate": 120}), NOW))
    bike.update(parse(msg(ride={"start": "2026-05-01T10:00:00Z", "distance_km": 5}), NOW))
    assert bike.value("last_ride", "distance_km") == 5
    assert bike.value("last_ride", "avg_heart_rate") is None
    copy = Bike.from_dict(bike.as_dict())
    assert copy.groups == bike.groups


async def add(hass, **fields):
    flow = await hass.config_entries.flow.async_init("avinox", context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM
    hook = flow["description_placeholders"]["webhook_id"]
    assert hook in flow["description_placeholders"]["webhook_url"]
    done = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Trail bike", "source": "Phone"} | fields)
    # No waiting here: a source can send as soon as the flow is done.
    assert hook in hass.data["webhook"]
    await hass.async_block_till_done()
    return hook, done


@pytest.fixture
async def client(hass, hass_client_no_auth):
    await hass.config.async_set_time_zone("UTC")
    assert await async_setup_component(hass, "avinox", {})
    return await hass_client_no_auth()


async def test_values_reach_the_sensors_and_survive_a_reload(hass, client, freezer: FrozenDateTimeFactory):
    freezer.move_to("2026-05-01T12:10:00Z")
    hook, done = await add(hass, serial="abc123")
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert hass.states.get("sensor.trail_bike_battery").state == "unknown"
    r = await client.post(f"/api/webhook/{hook}", json=msg(
        battery_pct=66, charging=True, odometer_km=1234.56, ride={"start": "2026-05-01T08:00:00Z", "moving_time_s": 4200}
    ) | {"bike": {"serial": "ABC123", "model": "M1"}})
    assert (r.status, await r.json()) == (200, {"ok": True, "taken": ["status", "last_ride"], "unknown": []})
    await hass.async_block_till_done()

    def states():
        return [hass.states.get(f"{e}").state for e in (
            "sensor.trail_bike_battery", "binary_sensor.trail_bike_charging", "sensor.trail_bike_odometer",
            "sensor.trail_bike_last_ride_moving_time", "sensor.trail_bike_last_reading", "sensor.trail_bike_charge_limit")]

    want = ["66", "on", "1234.56", "70.0", "2026-05-01T12:00:00+00:00", "unknown"]
    assert states() == want
    device = dr.async_get(hass).async_get_device_by_identifier(("avinox", "ABC123"), done["result"].entry_id)
    assert (device.model, device.serial_number) == ("M1", "ABC123")

    assert await hass.config_entries.async_reload(done["result"].entry_id)
    await hass.async_block_till_done()
    assert states() == want

    freezer.move_to("2026-05-01T13:01:00Z")
    async_fire_time_changed(hass, datetime(2026, 5, 1, 13, 1, tzinfo=UTC) + timedelta(seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert states()[:2] == ["66", "unknown"]


async def test_two_sources_share_one_bike(hass, client):
    phone, _ = await add(hass, serial="abc123")
    board, done = await add(hass, serial="ABC123", source="ESP32")
    assert (done["type"], done["reason"]) == (FlowResultType.ABORT, "source_added")
    assert len(hass.config_entries.async_entries("avinox")) == 1
    await client.post(f"/api/webhook/{phone}", json=msg(battery_pct=50))
    await client.post(f"/api/webhook/{board}", json=msg(at="2026-05-01T12:05:00Z", battery_pct=49))
    r = await client.post(f"/api/webhook/{phone}", json=msg(battery_pct=50))
    assert (await r.json())["taken"] == []
    await hass.async_block_till_done()
    assert hass.states.get("sensor.trail_bike_battery").state == "49"


async def test_the_same_source_again_replaces_its_webhook(hass, client):
    old, _ = await add(hass, serial="abc123")
    new, _ = await add(hass, serial="abc123")
    r = await client.post(f"/api/webhook/{old}", json=msg(battery_pct=1))
    assert await r.text() == ""
    r = await client.post(f"/api/webhook/{new}", json=msg(battery_pct=2))
    assert (await r.json())["ok"]


async def test_bikes_without_a_serial_stay_apart(hass, client):
    await add(hass)
    _, done = await add(hass)
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert len(hass.config_entries.async_entries("avinox")) == 2


async def test_a_serial_that_comes_later_lets_another_source_join(hass, client):
    hook, _ = await add(hass)
    await client.post(f"/api/webhook/{hook}", json=msg(battery_pct=5) | {"bike": {"serial": "abc123"}})
    await hass.async_block_till_done()
    _, done = await add(hass, serial="ABC123", source="ESP32")
    assert done["reason"] == "source_added"


async def test_bad_messages_say_what_is_wrong(hass, client):
    hook, _ = await add(hass)
    r = await client.post(f"/api/webhook/{hook}", data="nope")
    assert (r.status, await r.json()) == (400, {"ok": False, "error": "The message is not JSON"})
    r = await client.post(f"/api/webhook/{hook}", json=msg(battery_pct="full"))
    assert (await r.json())["error"] == "status.battery_pct is not a number"


async def test_a_deleted_bike_leaves_nothing(hass, client, hass_storage):
    hook, done = await add(hass)
    await client.post(f"/api/webhook/{hook}", json=msg(battery_pct=5))
    entry = done["result"].entry_id
    await hass.config_entries.async_remove(entry)
    await hass.async_block_till_done()
    assert f"avinox.{entry}" not in hass_storage
    assert await (await client.post(f"/api/webhook/{hook}", json=msg())).text() == ""


FULL = {
    "format": 1, "bike": {"serial": "ABC123"},
    "status": {"at": "2026-05-01T12:00:00Z", "battery_pct": 60, "charging": True, "charging_power_w": 180,
               "charging_done_at": "2026-05-01T14:30:00Z", "range_eco_km": 80, "range_trail_km": 50,
               "range_turbo_km": 30, "range_auto_km": 45},
    "last_ride": {"start": "2026-05-01T08:00:00Z", "distance_km": 20, "battery_used_pct": 30, "max_speed_kmh": 40,
                  "time_eco_s": 600, "time_boost_s": 0},
    "totals": {"at": "2026-05-01T12:00:00Z", "rides": 95, "distance_km": 1500, "climb_m": 30000, "moving_time_s": 7200},
}


async def test_range_charging_totals_and_battery_per_distance(hass, client, freezer: FrozenDateTimeFactory):
    freezer.move_to("2026-05-01T12:00:00Z")
    hook, _ = await add(hass)
    answer = await (await client.post(f"/api/webhook/{hook}", json=FULL)).json()
    assert answer == {"ok": True, "taken": ["status", "last_ride", "totals"], "unknown": []}
    await hass.async_block_till_done()

    def state(name):
        return hass.states.get(f"sensor.trail_bike_{name}").state

    assert float(state("range_in_eco")) == 80
    assert state("charging_power") == "180"
    assert state("charging_finishes") == "2026-05-01T14:30:00+00:00"
    assert (state("total_rides"), float(state("total_moving_time"))) == ("95", 2)
    assert (state("last_ride_battery_per_distance"), float(state("last_ride_time_in_boost"))) == ("1.5", 0)
    assert hass.states.get("sensor.trail_bike_total_distance").attributes["state_class"] == "total"

    # The power is only known as long as "charging" is; the end stays until it has passed.
    for time, power, done in (("13:30", "unknown", "2026-05-01T14:30:00+00:00"), ("14:31", "unknown", "unknown")):
        freezer.move_to(f"2026-05-01T{time}:00Z")
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert (state("charging_power"), state("charging_finishes")) == (power, done)


async def test_a_message_that_comes_in_during_a_reload_is_not_taken(hass, client):
    hook, done = await add(hass)
    started, go_on = asyncio.Event(), asyncio.Event()

    async def slow():
        yield b'{"format": 1, "status": {"at": "2026-05-01T12:00:00Z", '
        started.set()
        await go_on.wait()
        yield b'"battery_pct": 5}}'

    sending = hass.async_create_task(client.post(f"/api/webhook/{hook}", data=slow()))
    await started.wait()
    await asyncio.sleep(0.05)
    assert await hass.config_entries.async_unload(done["result"].entry_id)
    go_on.set()
    assert (await sending).status == 503


async def test_a_disabled_bike_takes_no_source(hass, client):
    _, done = await add(hass, serial="ABC123")
    await hass.config_entries.async_set_disabled_by(done["result"].entry_id, ConfigEntryDisabler.USER)
    flow = await hass.config_entries.flow.async_init("avinox", context={"source": SOURCE_USER})
    end = await hass.config_entries.flow.async_configure(flow["flow_id"], {"name": "x", "source": "y", "serial": "ABC123"})
    assert end["reason"] == "bike_disabled"
    assert len(done["result"].data["sources"]) == 1


async def test_the_webhook_is_not_in_the_registries(hass, client):
    hook, done = await add(hass)
    assert not hook.startswith(done["result"].data["bike_id"])


async def test_long_and_deep_messages_are_refused(hass, client):
    hook, _ = await add(hass)

    async def chunks():  # sent without a length
        for _ in range(40):
            yield b" " * 64 * 1024

    assert (await client.post(f"/api/webhook/{hook}", data=chunks())).status == 413
    for body in (b"[" * 200_000, b"\xff\xfe\x00"):
        answer = await client.post(f"/api/webhook/{hook}", data=body)
        assert (answer.status, (await answer.json())["ok"]) == (400, False)


RIDES = [
    {"start": "2026-03-02T10:10:00Z", "distance_km": 10, "climb_m": 100, "moving_time_s": 3600},
    {"start": "2026-03-02T10:50:00Z", "distance_km": 5},
    {"start": "2026-04-01T09:00:00+02:00", "distance_km": 20, "climb_m": 300, "moving_time_s": 7200},
]


async def test_the_ride_list_becomes_statistics(recorder_mock, hass, client):
    hook, done = await add(hass)
    entry_id = done["result"].entry_id
    ids = {statistic_id(entry_id, kind) for kind in ("distance", "climb", "moving_time")}

    async def send(at, rides):
        totals = {"at": at, "rides": len(rides or []), "ride_list": rides}
        answer = await client.post(f"/api/webhook/{hook}", json={"format": 1, "totals": totals})
        assert (await answer.json())["taken"] == ["totals"]
        await async_wait_recording_done(hass)
        return await stats()

    async def stats():
        return await get_instance(hass).async_add_executor_job(lambda: statistics_during_period(
            hass, datetime(2026, 1, 1, tzinfo=UTC), None, ids, "hour", None, {"sum", "change"}))

    def rows(found, kind):
        return [(datetime.fromtimestamp(r["start"], UTC).strftime("%m-%d %H"), round(r["sum"], 3), round(r["change"], 3))
                for r in found[statistic_id(entry_id, kind)]]

    found = await send("2026-05-01T12:00:00Z", RIDES)
    assert rows(found, "distance") == [("03-02 10", 15, 15), ("04-01 07", 35, 20)]
    assert rows(found, "moving_time") == [("03-02 10", 1, 1), ("04-01 07", 3, 2)]
    # A ride synced late goes to its own time, and the ones after it are counted on.
    late = {"start": "2026-03-10T10:00:00Z", "distance_km": 1}
    found = await send("2026-05-01T13:00:00Z", [*RIDES, late])
    assert rows(found, "distance") == [("03-02 10", 15, 15), ("03-10 10", 16, 1), ("04-01 07", 36, 20)]
    # A deleted ride goes.
    found = await send("2026-05-01T14:00:00Z", [RIDES[2]])
    assert rows(found, "distance") == [("04-01 07", 20, 20)]
    # Without a list there is nothing to draw, and nothing old stays for the next list.
    assert await send("2026-05-01T15:00:00Z", None) == {}
    found = await send("2026-05-01T16:00:00Z", [late])
    assert rows(found, "distance") == [("03-10 10", 1, 1)]
    await hass.config_entries.async_remove(entry_id)
    await async_wait_recording_done(hass)
    assert await stats() == {}


async def test_the_ride_list_follows_the_unit_system(recorder_mock, hass, client):
    hass.config.units = US_CUSTOMARY_SYSTEM
    hook, done = await add(hass)
    await client.post(f"/api/webhook/{hook}", json={"format": 1, "totals": {"at": "2026-05-01T12:00:00Z", "ride_list": RIDES}})
    await async_wait_recording_done(hass)
    listed = await get_instance(hass).async_add_executor_job(list_statistic_ids, hass)
    units = {s["statistic_id"].split("_", 1)[1]: s["statistics_unit_of_measurement"] for s in listed if s["source"] == "avinox"}
    assert units == {"distance": "mi", "climb": "ft", "moving_time": "h"}


@pytest.mark.parametrize(("rides", "error"), [
    ({}, "totals.ride_list is not a list"),
    ([{"distance_km": 1}], r"totals.ride_list \[0\] is not a ride with a start"),
    ([{"start": "2099-01-01T00:00:00Z"}], r"\[0\].start is in the future"),
    ([{"start": None}], r"\[0\].start is not a time"),
    ([{"start": "2026-03-02T10:10:00Z", "distance_km": -1}], r"\[0\].distance_km is not between"),
])
def test_bad_ride_lists_are_refused(rides, error):
    with pytest.raises(FormatError, match=error):
        parse({"format": 1, "totals": {"at": "2026-05-01T12:00:00Z", "ride_list": rides}}, NOW)


def test_power_and_end_go_when_charging_stops():
    bike = Bike()
    bike.update(parse(FULL, NOW))
    assert bike.value("status", "charging_done_at") == "2026-05-01T14:30:00+00:00"
    bike.update(parse(msg(at="2026-05-01T13:00:00Z", charging=False), NOW))
    assert bike.value("status", "charging_done_at") is None
    assert bike.value("status", "charging_power_w") is None
    assert bike.value("status", "range_eco_km") == 80


async def test_battery_per_distance_is_unknown_on_a_very_short_ride(hass, client):
    hook, _ = await add(hass)
    ride = {"start": "2026-05-01T08:00:00Z", "distance_km": 0.4, "battery_used_pct": 1}
    await client.post(f"/api/webhook/{hook}", json={"format": 1, "last_ride": ride})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.trail_bike_last_ride_battery_per_distance").state == "unknown"


async def test_the_card_and_dashboard_are_served(hass, client):
    for name, tag in (("card.js", "avinox-card"), ("dashboard.js", "ll-strategy-dashboard-avinox")):
        answer = await client.get(f"/avinox/{name}")
        assert answer.status == 200
        assert tag in await answer.text()


def test_every_sensor_has_a_name_and_the_card_and_dashboard_know_their_keys():
    folder = Path(__file__).parent.parent / "custom_components/avinox"
    strings = json.loads((folder / "strings.json").read_text())
    assert strings == json.loads((folder / "translations/en.json").read_text())
    keys = {d.key for d in SENSORS} | {"ride_battery_per_distance"}
    assert set(strings["entity"]["sensor"]) == keys
    for name in ("card.js", "dashboard.js"):
        text = (folder / "www" / name).read_text()
        used = set(re.findall(r'"((?:ride|total|charging|charge|last|battery)_\w+)"', text))
        assert len(used) > 9
        assert used <= keys
