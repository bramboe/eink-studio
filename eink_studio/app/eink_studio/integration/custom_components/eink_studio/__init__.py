"""Home Assistant integration for E-Ink Studio and its managed frames."""

from __future__ import annotations

import logging
import base64
import time

from .ai_access import McpView, register_assist
from .bluetooth_visits import listen_for_frames
from .frame_install import FrameInstallView
from .frame_setup import FRAME_PORT, FrameSetupView
from .nearby import exchange, kind_of, nearby
from .protocol import stock_name
from .proxy import proxy_details

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
import os

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
import voluptuous as vol
from homeassistant.helpers import config_validation as cv, instance_id

from .coordinator import PicPakCoordinator
from .ble import (
    async_echo_test,
    async_probe,
    async_protocol_test,
    async_read_characteristic,
    async_scan,
    async_write_characteristic,
)

DOMAIN = "eink_studio"
PLATFORMS = (Platform.SENSOR, Platform.EVENT, Platform.BINARY_SENSOR, Platform.IMAGE)
SERVICE_SHOW = "show"
SERVICE_NOTIFY = "notify"
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration domain."""
    hass.data.setdefault(DOMAIN, {})
    hass.http.register_view(FrameSetupView(hass))
    hass.http.register_view(FrameInstallView(hass))
    hass.http.register_view(McpView(hass, DOMAIN))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up E-Ink Studio from a config entry."""
    coordinator = PicPakCoordinator(hass, entry.data["url"])
    # Home Assistant answers to this name on the home network, also when the router gives it another number.
    coordinator.api.frames_find_us_at(f"http://{await instance_id.async_get(hass)}.local:{FRAME_PORT}")
    await coordinator.async_config_entry_first_refresh()
    hass.data[DOMAIN][entry.entry_id] = coordinator
    entry.async_on_unload(listen_for_frames(hass, entry, coordinator))
    if unregister := register_assist(hass, DOMAIN, coordinator.api):
        entry.async_on_unload(unregister)

    if not hass.services.has_service(DOMAIN, "nearby"):

        async def list_nearby(call):
            return {
                "screens": [
                    {
                        "address": address,
                        "name": info.name if kind_of(info) == "simulator" else stock_name(address),
                        "kind": kind_of(info),
                        "rssi": info.rssi,
                        # Home Assistant keeps the last advertisement for minutes after a frame stopped.
                        "ago": round(max(0.0, time.monotonic() - info.time), 1),
                        "proxy": info.source,
                        **proxy_details(hass, info.source),
                    }
                    for address, info in nearby(hass).items()
                ]
            }

        async def contact_c6(call):
            frame = call.data.get("frame")
            raw = base64.b64decode(frame, validate=True) if frame is not None else None
            try:
                return await exchange(hass, call.data["address"], raw, call.data.get("slot"))
            except HomeAssistantError as err:
                # Home Assistant's REST API drops the reason of a failed service, so return it.
                return {"error": str(err), "slot": getattr(err, "slot", None)}

        hass.services.async_register(
            DOMAIN, "nearby", list_nearby, schema=vol.Schema({}), supports_response=SupportsResponse.ONLY
        )
        hass.services.async_register(
            DOMAIN,
            "contact_c6",
            contact_c6,
            supports_response=SupportsResponse.ONLY,
            schema=vol.Schema(
                {
                    vol.Required("address"): cv.string,
                    vol.Optional("frame"): vol.All(cv.string, vol.Length(min=40000, max=40000)),
                    vol.Optional("slot"): vol.All(int, vol.Range(min=1, max=500)),
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SHOW):

        async def async_show(call: ServiceCall) -> None:
            """Send a saved design to the Builder's current output target."""
            coordinators = hass.data.get(DOMAIN, {})
            if not coordinators:
                raise HomeAssistantError("E-Ink Studio is not configured")
            design_id = call.data["design_id"]
            coordinator = next(iter(coordinators.values()))
            await coordinator.api.async_show_on_screens(design_id, call.data.get("target_device_ids"))
            await coordinator.async_request_refresh()

        hass.services.async_register(
            DOMAIN,
            SERVICE_SHOW,
            async_show,
            schema=vol.Schema(
                {
                    vol.Required("design_id"): cv.string,
                    vol.Optional("target_device_ids"): vol.All(cv.ensure_list, [cv.string]),
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_NOTIFY):

        async def async_notify(call: ServiceCall) -> None:
            """Render a short notification and show it on the Builder output."""
            coordinators = hass.data.get(DOMAIN, {})
            if not coordinators:
                raise HomeAssistantError("E-Ink Studio is not configured")
            coordinator = next(iter(coordinators.values()))
            await coordinator.api.async_notify(
                call.data.get("title", "PicPak"),
                call.data["message"],
                call.data.get("target_device_ids"),
                call.data["minutes"],
            )
            await coordinator.async_request_refresh()

        hass.services.async_register(
            DOMAIN,
            SERVICE_NOTIFY,
            async_notify,
            schema=vol.Schema(
                {
                    vol.Optional("title", default="PicPak"): vol.All(cv.string, vol.Length(min=1, max=80)),
                    vol.Required("message"): vol.All(cv.string, vol.Length(min=1, max=500)),
                    vol.Optional("target_device_ids"): vol.All(cv.ensure_list, [cv.string]),
                    vol.Optional("minutes", default=60): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, "ble_write"):

        async def async_ble_write(call: ServiceCall) -> None:
            """Write raw test bytes to a BLE characteristic through HA Bluetooth."""
            try:
                value = bytes.fromhex(call.data["value_hex"])
            except ValueError as err:
                raise HomeAssistantError("value_hex must be valid hexadecimal") from err
            if not value or len(value) > 256:
                raise HomeAssistantError("BLE test value must contain 1–256 bytes")
            await async_write_characteristic(
                hass,
                call.data["address"],
                call.data.get("characteristic", "FF01"),
                value,
                response=call.data.get("response", True),
            )
            _LOGGER.info(
                "PicPak BLE write: %s bytes to %s on %s",
                len(value),
                call.data.get("characteristic", "FF01"),
                call.data["address"],
            )

        hass.services.async_register(
            DOMAIN,
            "ble_write",
            async_ble_write,
            schema=vol.Schema(
                {
                    vol.Required("address"): vol.All(cv.string, vol.Length(min=1, max=64)),
                    vol.Optional("characteristic", default="FF01"): vol.All(
                        cv.string, vol.Length(min=4, max=36)
                    ),
                    vol.Required("value_hex"): vol.All(cv.string, vol.Length(min=2, max=512)),
                    vol.Optional("response", default=True): cv.boolean,
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, "ble_read"):

        async def async_ble_read(call: ServiceCall) -> None:
            """Read a raw characteristic and log the returned bytes as hex."""
            characteristic = call.data.get("characteristic", "FF01")
            value = await async_read_characteristic(hass, call.data["address"], characteristic)
            _LOGGER.info(
                "PicPak BLE read: %s bytes from %s on %s: %s",
                len(value),
                characteristic,
                call.data["address"],
                value.hex(" ").upper(),
            )

        hass.services.async_register(
            DOMAIN,
            "ble_read",
            async_ble_read,
            schema=vol.Schema(
                {
                    vol.Required("address"): vol.All(cv.string, vol.Length(min=1, max=64)),
                    vol.Optional("characteristic", default="FF01"): vol.All(
                        cv.string, vol.Length(min=4, max=36)
                    ),
                }
            ),
        )

    if not hass.services.has_service(DOMAIN, "ble_scan"):

        async def async_ble_scan(call: ServiceCall) -> ServiceResponse:
            """List Bluetooth devices that look like a PicPak (FF00 service or 'picpak' in the name)."""
            return {"devices": async_scan(hass)}

        hass.services.async_register(
            DOMAIN, "ble_scan", async_ble_scan, schema=vol.Schema({}), supports_response=SupportsResponse.ONLY
        )

    if not hass.services.has_service(DOMAIN, "ble_probe"):

        async def async_ble_probe(call: ServiceCall) -> ServiceResponse:
            """Read-only probe of a real frame: GATT layout and stock getters, never a write that changes it."""
            result = await async_probe(hass, call.data["address"], wait=call.data.get("wait", 4))
            _LOGGER.info("PicPak BLE probe of %s: %s", call.data["address"], result)
            return result

        hass.services.async_register(
            DOMAIN,
            "ble_probe",
            async_ble_probe,
            schema=vol.Schema(
                {
                    vol.Required("address"): vol.All(cv.string, vol.Length(min=1, max=64)),
                    vol.Optional("wait", default=4): vol.All(vol.Coerce(float), vol.Range(min=1, max=15)),
                }
            ),
            supports_response=SupportsResponse.ONLY,
        )

    if not hass.services.has_service(DOMAIN, "ble_echo_test"):

        async def async_ble_echo_test(call: ServiceCall) -> ServiceResponse:
            """Write random bytes and verify the simulator's echo notification."""
            size = call.data.get("size", 16)
            value = os.urandom(size)
            characteristic = call.data.get("characteristic", "FF01")
            result = await async_echo_test(
                hass,
                call.data["address"],
                characteristic,
                value,
                timeout=call.data.get("timeout", 5),
            )
            _LOGGER.info("PicPak BLE echo test on %s %s: %s", call.data["address"], characteristic, result)
            return result

        hass.services.async_register(
            DOMAIN,
            "ble_echo_test",
            async_ble_echo_test,
            schema=vol.Schema(
                {
                    vol.Required("address"): vol.All(cv.string, vol.Length(min=1, max=64)),
                    vol.Optional("characteristic", default="FF01"): vol.All(
                        cv.string, vol.Length(min=4, max=36)
                    ),
                    vol.Optional("size", default=16): vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
                    vol.Optional("timeout", default=5): vol.All(vol.Coerce(float), vol.Range(min=1, max=30)),
                }
            ),
            supports_response=SupportsResponse.ONLY,
        )

    if not hass.services.has_service(DOMAIN, "ble_protocol_test"):

        async def async_ble_protocol_test(call: ServiceCall) -> ServiceResponse:
            """Run a V0.5.0 protocol round trip with the simulator's current frame."""
            entries = hass.config_entries.async_entries(DOMAIN)
            coordinator = hass.data[DOMAIN].get(entries[0].entry_id) if entries else None
            if coordinator is None:
                raise HomeAssistantError("E-Ink Studio is not configured")
            frame = await coordinator.api.async_simulator_frame()
            if len(frame) != 30000:
                raise HomeAssistantError(f"Simulator frame has {len(frame)} bytes, expected 30000")
            result = await async_protocol_test(
                hass,
                call.data["address"],
                frame,
                image_id=call.data.get("image_id", 1),
                keep_image=call.data.get("keep_image", False),
            )
            _LOGGER.info("PicPak BLE protocol test on %s: ok=%s", call.data["address"], result["ok"])
            return result

        hass.services.async_register(
            DOMAIN,
            "ble_protocol_test",
            async_ble_protocol_test,
            schema=vol.Schema(
                {
                    vol.Required("address"): vol.All(cv.string, vol.Length(min=1, max=64)),
                    vol.Optional("image_id", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=700)),
                    vol.Optional("keep_image", default=False): cv.boolean,
                }
            ),
            supports_response=SupportsResponse.ONLY,
        )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a E-Ink Studio instance."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        hass.services.async_remove(DOMAIN, "nearby")
        hass.services.async_remove(DOMAIN, "contact_c6")
        hass.services.async_remove(DOMAIN, SERVICE_SHOW)
        hass.services.async_remove(DOMAIN, SERVICE_NOTIFY)
        hass.services.async_remove(DOMAIN, "ble_write")
        hass.services.async_remove(DOMAIN, "ble_read")
    return True
