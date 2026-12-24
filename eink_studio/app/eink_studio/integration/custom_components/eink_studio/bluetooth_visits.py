"""Frames with E-Ink Studio firmware that check in over Bluetooth.

A frame wakes up, says so, and waits a few seconds. Home Assistant connects and carries sealed packets between
the frame and the app. It cannot read or change them: only the frame and the app have the key.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time

from bleak import BleakClient, BleakError
from homeassistant.components import bluetooth
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

from . import protocol as p

_LOGGER = logging.getLogger(__name__)
TRY_FOR = 25  # the frame is awake for about this long
TRIES = 3
AT_ONCE = 2  # an ESP32 proxy keeps three connections; one stays free
CHUNK_MAX = 500


def _text(data: bytes) -> str:
    return base64.b64encode(data).decode()


async def _pass_on(api, packet: dict) -> dict | None:
    answer = await api.async_bluetooth_visit(packet)
    if "refused" in answer:
        _LOGGER.warning("The app did not accept a frame over Bluetooth: %s", answer["refused"])
        return None
    return {"visit": answer["visit"], "data": base64.b64decode(answer["data"])}


async def _talk(client, api, rssi: int | None) -> bool:
    hello = bytes(await client.read_gatt_char(p.VISIT_OUT))
    first = await _pass_on(api, {"hello": _text(hello)})
    if first is None:
        return False
    await client.write_gatt_char(p.VISIT_IN, first["data"], response=True)
    report = bytes(await client.read_gatt_char(p.VISIT_OUT))
    answer = await _pass_on(api, {"visit": first["visit"], "report": _text(report), "rssi": rssi})
    if answer is None:
        return False
    data = len(answer["data"]).to_bytes(4, "big") + answer["data"]
    size = max(20, min((getattr(client, "mtu_size", 0) or 23) - 3, CHUNK_MAX))
    for at in range(0, len(data), size):
        await client.write_gatt_char(p.VISIT_IN, data[at : at + size], response=True)
    if bytes(await client.read_gatt_char(p.VISIT_OUT)) != b"\x01":
        _LOGGER.warning("The frame did not accept the answer of the app")
        return False
    await _pass_on(api, {"visit": answer["visit"], "done": True})
    return True


async def visit(api, info, device_for=None) -> bool:
    """One check-in. The frame only calls once per wake, so reaching it is tried again from here."""
    until = time.monotonic() + TRY_FOR
    for number in range(TRIES):
        device = (device_for and device_for(info.address)) or info.device
        try:
            async with asyncio.timeout(60), BleakClient(device, timeout=12) as client:
                if client.services.get_characteristic(p.VISIT_OUT) is not None:
                    return await _talk(client, api, info.rssi)
                # Remembered from when the frame was in setup, or had other firmware.
                clear = getattr(client, "clear_cache", None)
                if clear:
                    await clear()
        except (BleakError, TimeoutError, OSError) as err:
            _LOGGER.debug("Bluetooth check-in, attempt %s: %s", number + 1, type(err).__name__)
        except HomeAssistantError as err:
            _LOGGER.warning("The app did not answer a frame on Bluetooth: %s", err)
            return False
        if time.monotonic() > until:
            break
        await asyncio.sleep(0.5)
    _LOGGER.info("A frame called over Bluetooth, but the connection did not last")
    return False


def listen_for_frames(hass, entry, coordinator):
    """Answer the frames of this app from now on. Returns what stops it."""
    busy: set[str] = set()
    room = asyncio.Semaphore(AT_ONCE)

    def known(address: str) -> bool:
        return any((d.get("wifi") or {}).get("mac") == address for d in (coordinator.data or {}).values())

    async def answer(info, address: str) -> None:
        try:
            async with room:
                if await visit(
                    coordinator.api,
                    info,
                    lambda a: bluetooth.async_ble_device_from_address(hass, a, connectable=True),
                ):
                    await coordinator.async_request_refresh()
        finally:
            busy.discard(address)

    @callback
    def heard(info, _change) -> None:
        address = info.address.upper()
        if address in busy or not known(address):
            return
        busy.add(address)
        entry.async_create_background_task(hass, answer(info, address), f"eink_studio visit {address}")

    return bluetooth.async_register_callback(
        hass,
        heard,
        {"service_uuid": p.VISIT_SERVICE, "connectable": True},
        bluetooth.BluetoothScanningMode.PASSIVE,
    )
