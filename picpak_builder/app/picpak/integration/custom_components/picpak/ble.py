"""Short-lived GATT operations routed through Home Assistant Bluetooth."""

from __future__ import annotations

import asyncio
import uuid

from bleak import BleakClient, BleakError
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError


def normalize_uuid(value: str) -> str:
    """Accept a short 16-bit UUID or a full UUID and return canonical form."""
    short_uuid = value.strip().lower()
    if len(short_uuid) == 4:
        short_uuid = f"0000{short_uuid}-0000-1000-8000-00805f9b34fb"
    try:
        return str(uuid.UUID(short_uuid))
    except ValueError as err:
        raise HomeAssistantError("Invalid BLE characteristic UUID") from err


async def async_write_characteristic(
    hass: HomeAssistant,
    address: str,
    characteristic: str,
    value: bytes,
    *,
    response: bool = True,
) -> None:
    """Connect once via HA's selected Bluetooth adapter/proxy, write, disconnect."""
    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        reason = bluetooth.async_address_reachability_diagnostics(
            hass, address, bluetooth.BluetoothReachabilityIntent.CONNECTION
        )
        raise HomeAssistantError(f"PicPak BLE device is unreachable: {reason}")

    char_uuid = normalize_uuid(characteristic)
    try:
        async with BleakClient(ble_device, timeout=12) as client:
            await client.write_gatt_char(char_uuid, value, response=response)
    except (BleakError, asyncio.TimeoutError, OSError) as err:
        raise HomeAssistantError(f"BLE write to {char_uuid} failed: {err}") from err


async def async_read_characteristic(
    hass: HomeAssistant,
    address: str,
    characteristic: str,
) -> bytes:
    """Connect once via HA's selected Bluetooth adapter/proxy, read, disconnect."""
    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        reason = bluetooth.async_address_reachability_diagnostics(
            hass, address, bluetooth.BluetoothReachabilityIntent.CONNECTION
        )
        raise HomeAssistantError(f"PicPak BLE device is unreachable: {reason}")

    char_uuid = normalize_uuid(characteristic)
    try:
        async with BleakClient(ble_device, timeout=12) as client:
            return bytes(await client.read_gatt_char(char_uuid))
    except (BleakError, asyncio.TimeoutError, OSError) as err:
        raise HomeAssistantError(f"BLE read from {char_uuid} failed: {err}") from err


ECHO_MAGIC = 0xEC
ECHO_HEADER_LEN = 4


def parse_echo_frame(frame: bytes) -> dict:
    """Parse the C6 simulator's echo notification: EC seq char len payload xor."""
    if len(frame) < ECHO_HEADER_LEN + 1 or frame[0] != ECHO_MAGIC:
        raise ValueError("not an echo frame")
    length = frame[3]
    if len(frame) != ECHO_HEADER_LEN + length + 1:
        raise ValueError("echo length mismatch")
    checksum = 0
    for byte in frame[:-1]:
        checksum ^= byte
    if checksum != frame[-1]:
        raise ValueError("echo checksum mismatch")
    return {
        "seq": frame[1],
        "characteristic": f"FF{frame[2]:02X}",
        "payload": frame[ECHO_HEADER_LEN:ECHO_HEADER_LEN + length],
    }


async def async_echo_test(
    hass: HomeAssistant,
    address: str,
    characteristic: str,
    value: bytes,
    *,
    timeout: float = 5.0,
) -> dict:
    """Subscribe to notifications, write `value`, and wait for the echo frame."""
    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        reason = bluetooth.async_address_reachability_diagnostics(
            hass, address, bluetooth.BluetoothReachabilityIntent.CONNECTION
        )
        raise HomeAssistantError(f"PicPak BLE device is unreachable: {reason}")

    char_uuid = normalize_uuid(characteristic)
    loop = asyncio.get_running_loop()
    received: asyncio.Future[bytes] = loop.create_future()

    def _on_notify(_sender, data: bytearray) -> None:
        if not received.done():
            received.set_result(bytes(data))

    try:
        async with BleakClient(ble_device, timeout=12) as client:
            await client.start_notify(char_uuid, _on_notify)
            started = loop.time()
            await client.write_gatt_char(char_uuid, value, response=True)
            try:
                frame = await asyncio.wait_for(received, timeout)
            except asyncio.TimeoutError:
                return {"ok": False, "error": f"no notification within {timeout:.0f} s"}
            latency_ms = round((loop.time() - started) * 1000)
            await client.stop_notify(char_uuid)
    except (BleakError, asyncio.TimeoutError, OSError) as err:
        raise HomeAssistantError(f"BLE echo test on {char_uuid} failed: {err}") from err

    result = {"ok": False, "latency_ms": latency_ms, "raw": frame.hex(" ").upper()}
    try:
        echo = parse_echo_frame(frame)
    except ValueError as err:
        result["error"] = str(err)
        return result
    expected = value[: len(echo["payload"])]
    result.update(
        seq=echo["seq"],
        echoed_characteristic=echo["characteristic"],
        echoed_bytes=len(echo["payload"]),
        sent_bytes=len(value),
        ok=echo["payload"] == expected and len(echo["payload"]) > 0,
    )
    if not result["ok"]:
        result["error"] = "echo payload does not match the written bytes"
    return result
