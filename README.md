<p align="center"><img src="docs/icon.svg" width="128" alt="Avinox (Unofficial) icon"></p>

# Avinox (Unofficial) for Home Assistant

Shows a DJI Avinox e-bike in Home Assistant: battery, range, charging, battery
health, odometer, the last ride and the totals of all rides. Not made or supported by DJI. Avinox is a trademark of its owner.

The values come from sources, and several can share one bike:

- **[ZevoSync](https://github.com/Pr0zak/zevosync)** (Android): connect Home
  Assistant in its settings. It adds the bike by itself.
- **Your own app or device:** see [docs/FORMAT.md](docs/FORMAT.md).

Reading the bike directly over Bluetooth is not built. It needs a way to keep a
new device paired with the bike.

## Card

<img src="docs/card.png" width="426" alt="The card: battery, charging, range in each mode, the last ride and all rides">

Edit a dashboard, choose Add card → By card and search for "Avinox". The card's
settings choose the bike and which parts it shows. A tap on a value opens its
history. In YAML:

```yaml
type: custom:avinox-card
name: Trail bike        # optional
show_range: true        # each part is shown unless it is false
show_last_ride: true
show_modes: true
show_totals: true
```

## Dashboard

Settings → Dashboards → Add dashboard → Avinox e-bike. It has the card, more
values of the last ride, the battery over two weeks, and distance, climb and
moving time per week, for each bike. The charts start when the bike is added.

After installing or updating the integration, reload the page once to see the
card and dashboard.

## Install

Copy `custom_components/avinox` to the `custom_components` folder of your Home
Assistant configuration and restart. Needs Home Assistant 2026.10 or newer.

## Development

```
uv venv --python 3.14 && uv pip install pytest-homeassistant-custom-component
.venv/bin/python -m pytest
```

`model.py` holds the format and how sources are combined, without Home Assistant,
so a Bluetooth source can use it too.
