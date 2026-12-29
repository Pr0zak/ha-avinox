"""The webhooks of a bike's sources."""

from __future__ import annotations

from http import HTTPStatus
import json

from aiohttp import web

from homeassistant.components import webhook
from homeassistant.core import HomeAssistant, callback

from .const import CONF_SOURCES, DOMAIN
from .coordinator import AvinoxConfigEntry
from .model import FormatError

MAX_BODY = 2 * 1024 * 1024
MAX_UNKNOWN = 50


@callback
def async_update(hass: HomeAssistant, entry: AvinoxConfigEntry) -> None:
    """Listen to exactly the sources of the entry. Those that stay are not interrupted."""
    coordinator = entry.runtime_data
    names = entry.data[CONF_SOURCES]
    for webhook_id in coordinator.webhooks - names.keys():
        webhook.async_unregister(hass, webhook_id)
    for webhook_id in names.keys() - coordinator.webhooks:
        # Not limited to the home network: a phone may reach Home Assistant from elsewhere.
        webhook.async_register(
            hass, DOMAIN, f"{entry.title}: {names[webhook_id]}", webhook_id, _handler(entry), local_only=False
        )
    coordinator.webhooks = set(names)


@callback
def async_stop(hass: HomeAssistant, entry: AvinoxConfigEntry) -> None:
    """Stop listening."""
    coordinator = entry.runtime_data
    for webhook_id in coordinator.webhooks:
        webhook.async_unregister(hass, webhook_id)
    coordinator.webhooks = set()


def _handler(entry: AvinoxConfigEntry):
    coordinator = entry.runtime_data

    async def handle(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        # Not the length the sender states: it can be missing.
        body = bytearray()
        async for chunk in request.content.iter_chunked(64 * 1024):
            body += chunk
            if len(body) > MAX_BODY:
                return _error("The message is too long", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        if webhook_id not in coordinator.webhooks:
            # Stopped while the message came in: its values would be lost.
            return _error("The bike is being reloaded", HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            message, taken = coordinator.receive(json.loads(body))
        except FormatError as err:
            return _error(str(err))
        except (ValueError, RecursionError):
            return _error("The message is not JSON")
        return web.json_response({"ok": True, "taken": taken, "unknown": message.unknown[:MAX_UNKNOWN]})

    return handle


def _error(text: str, status: HTTPStatus = HTTPStatus.BAD_REQUEST) -> web.Response:
    return web.json_response({"ok": False, "error": text}, status=status)
