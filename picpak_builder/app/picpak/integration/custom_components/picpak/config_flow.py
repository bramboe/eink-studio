"""Config flow for connecting Home Assistant to PicPak Builder."""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import aiohttp
from homeassistant import config_entries
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol

from . import DOMAIN
from .api import PicPakApi

DEFAULT_URL = "http://local-picpak-builder:8099"


async def _validate_connection(hass: HomeAssistant, url: str) -> None:
    """Validate URL shape and confirm the Builder health endpoint responds."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("invalid_url")
    await PicPakApi(hass, url).async_health()


class PicPakConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a user-provided PicPak Builder API URL."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        """Ask for the Builder URL and verify it before creating the entry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            try:
                await _validate_connection(self.hass, url)
            except (HomeAssistantError, aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(url.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="PicPak Builder", data={CONF_URL: url})

        schema = vol.Schema({vol.Required(CONF_URL, default=DEFAULT_URL): str})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
