<p align="center"><img src="docs/icon.svg" width="128" alt="Avinox (Unofficial) icon"></p>

# Avinox (Unofficial) for Home Assistant

Shows a DJI Avinox e-bike in Home Assistant: battery, range, charging, battery
health, odometer, the last ride and the totals of all rides. Not made or
supported by DJI. Avinox is a trademark of its owner.

The values come from sources, and several can share one bike:

- **[ZevoSync](https://github.com/Pr0zak/zevosync)** (Android): connect Home
  Assistant in its settings. It adds the bike automatically.
- **Your own app or device:** see [docs/FORMAT.md](docs/FORMAT.md).

Reading the bike directly over Bluetooth is not built. It needs a way to keep a
new device paired with the bike.

## Install

Needs Home Assistant 2026.10 or newer. Everything is done in Home Assistant's own
pages with [HACS](https://www.hacs.xyz/docs/use/), the store for community
integrations.

[![Open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Pr0zak&repository=ha-avinox&category=integration)

1. Use the button above, or add the repository by hand: open **HACS**, choose
   **⋮ → Custom repositories**, paste `https://github.com/Pr0zak/ha-avinox`,
   choose the type **Integration** and select **Add**.
2. Search for **Avinox** in HACS, open it and select **Download**.
3. Restart Home Assistant: **Settings → System**, the power button at the top
   right, **Restart Home Assistant**.

### Add the bike

With ZevoSync (0.27.0 or newer): open **Settings → Integrations → Home
Assistant** in the app, choose **Connect** and sign in with an administrator
account. The bike then shows under **Settings → Devices & services → Avinox
(Unofficial)**. The app sends the values after each sync.

With another app or device: **Settings → Devices & services → Add integration →
Avinox (Unofficial)**. The form shows the address to send to, see
[docs/FORMAT.md](docs/FORMAT.md).

After adding the first bike, reload the page once so the browser loads the card and
dashboard.

### Update and remove

HACS shows new versions under **Settings → Updates**. Restart Home Assistant
after an update.

To remove it, delete the bike under **Settings → Devices & services → Avinox
(Unofficial)** first, which also deletes its values and charts. Then remove the
download in HACS and restart.

### Without HACS

Copy `custom_components/avinox` to the `custom_components` folder of the Home
Assistant configuration and restart.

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
moving time per week, for each bike. With ZevoSync the charts per week
also have the rides from before the bike was added.

## Related projects

- **[ZevoSync](https://github.com/Pr0zak/zevosync):** Android app that downloads
  the rides from the bike over Bluetooth, shows them on the phone, and sends the
  values to this integration.
- **[Avinox Ride Explorer](https://avinox-beta.avinoxride.workers.dev/):**
  an independent website that shows Avinox ride files in the browser. It does not
  send anything to Home Assistant; ZevoSync can import its zip.

## Development

```
uv venv --python 3.14 && uv pip install -r requirements-test.txt
.venv/bin/python -m pytest
```

`model.py` holds the format and how sources are combined, without Home Assistant,
so a Bluetooth source can use it too.
