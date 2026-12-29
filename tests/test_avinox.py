from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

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
    (msg(battery_pct=101), "status.battery_pct is not between 0 and 100"),
    (msg(battery_pct=True), "status.battery_pct is not a number"),
    (msg(battery_pct=float("nan")), "status.battery_pct is not between"),
    (msg(charging=1), "status.charging is not true or false"),
    ({"format": 1, "status": 5}, "status is not an object"),
    ({"format": 1, "bike": {"serial": ""}}, "bike.serial is not a text"),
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
    assert await async_setup_component(hass, "webhook", {})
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
