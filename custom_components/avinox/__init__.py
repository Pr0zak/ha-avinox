"""Avinox e-bikes in Home Assistant.

One config entry is one bike. Its sources (ZevoSync, or anything that follows
docs/FORMAT.md) each send to their own webhook.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import history, sources
from .const import DOMAIN
from .coordinator import AvinoxConfigEntry, AvinoxCoordinator, store

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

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

    sources.async_update(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AvinoxConfigEntry) -> bool:
    """Unload a bike."""
    # First, so no message is taken that is not saved.
    sources.async_stop(hass, entry)
    await entry.runtime_data.async_save()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: AvinoxConfigEntry) -> None:
    """Delete the saved values and the statistics with the bike."""
    history.async_clear(hass, entry.entry_id)
    await store(hass, entry.entry_id).async_remove()
