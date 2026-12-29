<p align="center"><img src="docs/icon.svg" width="128" alt="Avinox (Unofficial) icon"></p>

# Avinox (Unofficial) for Home Assistant

Shows a DJI Avinox e-bike in Home Assistant: battery, charging, charge limit,
battery health, odometer and the last ride. Not made or supported by DJI. Avinox is a trademark of its owner.

The values come from sources, and several can share one bike:

- **[ZevoSync](https://github.com/Pr0zak/zevosync)** (Android): connect Home
  Assistant in its settings. It adds the bike by itself.
- **Your own app or device:** see [docs/FORMAT.md](docs/FORMAT.md).

Reading the bike directly over Bluetooth is not built. It needs a way to keep a
new device paired with the bike.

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
