"""Coordinator that keeps Home Assistant in sync with Builder devices."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PicPakApi

_LOGGER = logging.getLogger(__name__)


class PicPakCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Fetch Builder device state on a modest polling interval."""

    def __init__(self, hass: HomeAssistant, base_url: str) -> None:
        self.api = PicPakApi(hass, base_url)
        super().__init__(
            hass,
            _LOGGER,
            name="PicPak Builder",
            update_interval=timedelta(seconds=15),
        )

    async def _async_update_data(self) -> dict[str, dict]:
        """Fetch current devices, keyed by stable Builder device ID."""
        try:
            return {device["id"]: device for device in await self.api.async_devices()}
        except Exception as err:
            raise UpdateFailed(f"Cannot read PicPak Builder devices: {err}") from err
