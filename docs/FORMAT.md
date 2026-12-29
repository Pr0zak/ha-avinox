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
  }
}
```

Only `format` is required. `status` needs `at`, `last_ride` needs `start`; both
are ISO 8601 times with a time zone.

| `status` | |
|---|---|
| `at` | when the bike had these values |
| `battery_pct`, `charge_limit_pct`, `battery_health_pct` | 0 to 100 |
| `charging` | `true` or `false` |
| `charge_cycles` | number |
| `odometer_km` | km |

| `last_ride` | |
|---|---|
| `start` | when the ride started |
| `distance_km`, `climb_m`, `moving_time_s` | km, m, s |
| `battery_used_pct` | battery used, % |
| `avg_heart_rate` | beats per minute |
| `avg_pedaling_power_w`, `avg_motor_power_w` | W |

Always send these units. Home Assistant shows them in its own.

## 3. How sources are combined

- A `status` or `last_ride` older than the one held is left out.
- A field left out of `status` keeps its value. `null` makes it unknown. Leave out
  what you do not know; do not send 0.
- A new `last_ride` starts empty.
- `charging` becomes unknown when the last status is more than an hour old.

## 4. Answers

| Answer | Meaning |
|---|---|
| 200 `{"ok": true, "taken": ["status"], "unknown": []}` | `taken`: the groups used. `unknown`: fields this version does not know |
| 200, empty | Home Assistant does not know this address (any more) |
| 400 `{"ok": false, "error": "status.at is missing"}` | nothing was used |

`{"format": 1}` alone tests the address and changes nothing.

New fields can be added to format 1. A change that breaks senders gets a new
number.
