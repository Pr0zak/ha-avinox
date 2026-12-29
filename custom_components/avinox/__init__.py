"""Avinox e-bikes in Home Assistant.

One config entry is one bike. Its sources (ZevoSync, or anything that follows
docs/FORMAT.md) each send to their own webhook.
"""

from __future__ import annotations

from http import HTTPStatus
import json
from pathlib import Path

from aiohttp import web

from homeassistant.components import frontend, webhook
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import history
from .const import CONF_SOURCES, DOMAIN
from .coordinator import AvinoxConfigEntry, AvinoxCoordinator, store
from .model import FormatError

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

MAX_BODY = 2 * 1024 * 1024

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

WWW = Path(__file__).parent / "www"
SCRIPTS = ("card.js", "dashboard.js")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Offer the bike card and the bike dashboard in Home Assistant's own "Add" dialogs."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"/{DOMAIN}/{name}", str(WWW / name), True) for name in SCRIPTS]
    )
    # The version lets browsers fetch the files again after an update.
    version = (await async_get_integration(hass, DOMAIN)).version
    for name in SCRIPTS:
        frontend.add_extra_js_url(hass, f"/{DOMAIN}/{name}?v={version}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AvinoxConfigEntry) -> bool:
    """Set up a bike."""
    coordinator = AvinoxCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def handle(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        if (request.content_length or 0) > MAX_BODY:
            return _error("The message is too long", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        try:
            message, taken = coordinator.receive(json.loads(await request.text()))
        except FormatError as err:
            return _error(str(err))
        except ValueError:
            return _error("The message is not JSON")
        return web.json_response({"ok": True, "taken": taken, "unknown": message.unknown})

    for webhook_id, name in entry.data[CONF_SOURCES].items():
        # Not limited to the home network: a phone may reach Home Assistant from elsewhere.
        webhook.async_register(hass, DOMAIN, f"{entry.title}: {name}", webhook_id, handle, local_only=False)
        entry.async_on_unload(lambda webhook_id=webhook_id: webhook.async_unregister(hass, webhook_id))
    return True


def _error(text: str, status: HTTPStatus = HTTPStatus.BAD_REQUEST) -> web.Response:
    return web.json_response({"ok": False, "error": text}, status=status)


async def async_unload_entry(hass: HomeAssistant, entry: AvinoxConfigEntry) -> bool:
    """Unload a bike."""
    await entry.runtime_data.async_save()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: AvinoxConfigEntry) -> None:
    """Delete the saved values and the statistics with the bike."""
    history.async_clear(hass, entry.entry_id)
    await store(hass, entry.entry_id).async_remove()
