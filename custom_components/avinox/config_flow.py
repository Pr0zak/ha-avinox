"""Adds a bike, or another source to a bike that is already there."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.network import NoURLAvailableError

from .const import CONF_BIKE_ID, CONF_SOURCES, DOMAIN

CONF_NAME = "name"
CONF_SOURCE = "source"
CONF_SERIAL = "serial"

SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME, default="Bike"): str,
        probatio.Required(CONF_SOURCE, default="My device"): str,
        probatio.Optional(CONF_SERIAL): str,
    }
)


class AvinoxConfigFlow(ConfigFlow, domain=DOMAIN):
    """The form shows the webhook the source has to send to.

    ZevoSync fills in this form itself after its user signs in: it reads the webhook ID
    from the form's placeholders. They are part of what other projects rely on.
    """

    VERSION = 1

    def __init__(self) -> None:
        """Pick the webhook ID the form shows."""
        self._webhook_id = webhook.async_generate_id()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the webhook and ask for the names."""
        if user_input is None:
            try:
                url = webhook.async_generate_url(self.hass, self._webhook_id)
            except NoURLAvailableError:
                url = webhook.async_generate_path(self._webhook_id)
            return self.async_show_form(
                step_id="user",
                data_schema=SCHEMA,
                description_placeholders={"webhook_url": url, "webhook_id": self._webhook_id},
            )

        source = user_input[CONF_SOURCE].strip() or "Source"
        serial = (user_input.get(CONF_SERIAL) or "").strip().upper()
        if serial:
            # Another source of a bike that is there: one device, not two.
            if entry := await self.async_set_unique_id(serial):
                # The same source again replaces its old webhook.
                sources = {k: v for k, v in entry.data[CONF_SOURCES].items() if v != source}
                self.hass.config_entries.async_update_entry(
                    entry, data=entry.data | {CONF_SOURCES: sources | {self._webhook_id: source}}
                )
                # Wait for it: the source may send as soon as it has the answer.
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="source_added")
        return self.async_create_entry(
            title=user_input[CONF_NAME].strip() or "Bike",
            data={CONF_BIKE_ID: serial or self._webhook_id[:16], CONF_SOURCES: {self._webhook_id: source}},
        )
