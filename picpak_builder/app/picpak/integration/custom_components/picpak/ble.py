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
        raise HomeAssistantError("Ongeldige BLE-characteristic-UUID") from err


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
