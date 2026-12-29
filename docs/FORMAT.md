# Sending a bike's values

Anything that can make an HTTP request can send values: an app, an ESP32, a
script. Several sources can send the same bike.

## 1. Get an address

In Home Assistant: Settings → Devices & services → Add integration → Avinox (Unofficial).
The form shows the address (a webhook). Anyone who has it can send values, so
keep it like a password. It needs no other sign-in.

Give each source its own address and the bike's serial number. Sources with the
same serial number share one bike. The same source name again replaces that
source's address.

An app can fill in the form itself with an administrator's access token:

1. `POST /api/config/config_entries/flow` with `{"handler": "avinox"}`. HTTP 404
   means the integration is not installed. The answer has `flow_id` and, in
   `description_placeholders`, `webhook_id`.
2. `POST /api/config/config_entries/flow/<flow_id>` with `name`, `source` and,
   when known, `serial`. It worked when `type` is `create_entry`, or when
   `reason` is `source_added` (the bike was already there).
3. Send to `/api/webhook/<webhook_id>`. The token is not needed any more.

## 2. Send values

`POST` JSON to the address:

```json
{
  "format": 1,
  "bike": {"serial": "ABC123", "model": "M1"},
  "status": {
    "at": "2026-05-01T12:00:00+00:00",
    "battery_pct": 66,
    "charging": false
  },
  "last_ride": {
    "start": "2026-05-01T08:00:00+00:00",
    "distance_km": 21.1
  },
  "totals": {
    "at": "2026-05-01T12:00:00+00:00",
    "rides": 95
  }
}
```

Only `format` is required. `status` and `totals` need `at`, `last_ride` needs
`start`; these are ISO 8601 times with a time zone.

| `status` | |
|---|---|
| `at` | when the bike had these values |
| `battery_pct`, `charge_limit_pct`, `battery_health_pct` | 0 to 100 |
| `charging` | `true` or `false` |
| `charge_cycles` | number |
| `odometer_km` | km |
| `charging_power_w` | W, while charging |
| `charging_done_at` | when charging ends (time), while charging |
| `range_eco_km`, `range_trail_km`, `range_turbo_km`, `range_auto_km` | range with the charge at `at`, km |

| `last_ride` | |
|---|---|
| `start` | when the ride started |
| `distance_km`, `climb_m`, `moving_time_s` | km, m, s |
| `battery_used_pct` | battery used, % |
| `avg_heart_rate` | beats per minute |
| `max_heart_rate` | beats per minute |
| `avg_speed_kmh`, `max_speed_kmh` | km/h |
| `avg_cadence` | rpm |
| `avg_pedaling_power_w`, `max_pedaling_power_w` | W |
| `avg_motor_power_w`, `max_motor_power_w` | W |
| `pedaling_energy_kj` | kJ |
| `time_off_s`, `time_eco_s`, `time_trail_s`, `time_turbo_s`, `time_auto_s`, `time_boost_s` | moving time in each mode, s. 0 when it was not used |

| `totals` | |
|---|---|
| `at` | when they were counted |
| `rides` | number of rides |
| `distance_km`, `climb_m`, `moving_time_s` | of all rides together |
| `ride_list` | every ride, for the charts per week: a list of up to 10,000 `{"start", "distance_km", "climb_m", "moving_time_s"}`. Always the whole list: a ride that is no longer in it is removed from the charts |

Always send these units. Home Assistant shows them in its own.

## 3. How sources are combined

- A `status`, `last_ride` or `totals` older than the one held is left out.
- A field left out of `status` keeps its value. `null` makes it unknown. Leave out
  what you do not know; do not send 0.
- A new `last_ride` starts empty.
- `charging` and `charging_power_w` become unknown when the last status is more
  than an hour old, `charging_done_at` when it has passed. The last two are
  cleared when `charging` is not true.
- Send the ranges as `null` when a newer battery level came without them.
- Only a source that has all rides should send `totals`: the newest are shown.

## 4. Answers

| Answer | Meaning |
|---|---|
| 200 `{"ok": true, "taken": ["status"], "unknown": []}` | `taken`: the groups used. `unknown`: fields this version does not know, at most 50 |
| 200, empty | Home Assistant does not know this address (any more) |
| 400 `{"ok": false, "error": "status.at is missing"}` | nothing was used |
| 413 | the message is longer than 2 MiB; nothing was used |
| 503 | the bike is being reloaded; send again |

`{"format": 1}` alone tests the address and changes nothing.

New fields can be added to format 1. A change that breaks senders gets a new
number.
