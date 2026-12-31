"""Async client for the E-Ink Studio HTTP API."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import aiohttp

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession


try:
    VERSION = json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf-8")).get(
        "version", ""
    )
except (OSError, ValueError):
    VERSION = ""
# Sent with every call so Builder knows which integration version Home Assistant runs.
HEADERS = {"X-EInk-Studio-Integration": VERSION} if VERSION else {}


class PicPakApi:
    """Small HTTP client used by config flow, coordinator and services."""

    def __init__(self, hass, base_url: str) -> None:
        self._session = async_get_clientsession(hass)
        self.base_url = base_url.rstrip("/")
        self._headers = dict(HEADERS)

    def frames_find_us_at(self, address: str) -> None:
        """Tell the app, with every call, where a frame can always find it. See frame_network.py there."""
        self._headers["X-EInk-Studio-Frames"] = address

    async def _request(self, method: str, path: str, **kwargs):
        try:
            async with self._session.request(
                method,
                f"{self.base_url}{path}",
                timeout=aiohttp.ClientTimeout(total=10),
                headers=self._headers,
                **kwargs,
            ) as response:
                response.raise_for_status()
                if response.status == 204:
                    return None
                return await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise HomeAssistantError(f"E-Ink Studio API request failed: {err}") from err

    async def async_health(self) -> dict:
        """Check that the configured Builder is reachable."""
        return await self._request("GET", "/api/health")

    async def async_devices(self) -> list[dict]:
        """Return the devices currently known to Builder."""
        return await self._request("GET", "/api/devices")

    async def async_bluetooth_visit(self, packet: dict) -> dict:
        """Pass on one packet of a frame that checks in over Bluetooth."""
        return await self._request("POST", "/api/bluetooth-visits", json=packet)

    async def async_show_on_screens(self, design_id: str, target_device_ids: list[str] | None = None) -> dict:
        """Display one saved item on selected screens, or every screen by default."""
        devices = await self.async_devices()
        targets = target_device_ids or [device["id"] for device in devices]
        return await self._request(
            "POST",
            "/api/devices/assign",
            json={"device_ids": targets, "assignment": {"type": "item", "item_id": design_id}},
        )

    async def async_mcp(self, body: bytes, key: str) -> tuple[int, bytes]:
        """Pass one MCP request on to the app, which checks the key and decides what AI may do."""
        try:
            async with self._session.post(
                f"{self.base_url}/api/mcp",
                data=body,
                headers={**HEADERS, "Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                timeout=aiohttp.ClientTimeout(total=60),
            ) as response:
                return response.status, await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"E-Ink Studio cannot be reached: {err}") from err

    async def async_assist_tools(self) -> dict:
        """The tools Assist may use now; none while the user has AI switched off."""
        return await self._request("GET", "/api/ai/assist")

    async def async_assist_call(self, name: str, arguments: dict) -> dict:
        return await self._request("POST", "/api/ai/assist", json={"name": name, "arguments": arguments})

    async def async_panel_image(self, screen_id: str) -> bytes:
        """The picture on the panel of a screen (PNG)."""
        return await self._bytes(f"/api/devices/{quote(screen_id, safe='')}/panel-image")

    async def async_simulator_frame(self) -> bytes:
        """Return the 30,000-byte framebuffer the software simulator currently shows."""
        return await self._bytes("/api/devices/simulator/frame")

    async def _bytes(self, path: str) -> bytes:
        try:
            async with self._session.get(
                f"{self.base_url}{path}", timeout=aiohttp.ClientTimeout(total=10), headers=HEADERS
            ) as response:
                response.raise_for_status()
                return await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"E-Ink Studio picture request failed: {err}") from err

    async def async_notify(
        self, title: str, message: str, target_device_ids: list[str] | None = None, minutes: int = 60
    ) -> dict:
        """Show a notification through E-Ink Studio for a while."""
        payload = {"title": title, "message": message, "minutes": minutes}
        if target_device_ids:
            payload["target_device_ids"] = target_device_ids
        return await self._request("POST", "/api/notify", json=payload)
