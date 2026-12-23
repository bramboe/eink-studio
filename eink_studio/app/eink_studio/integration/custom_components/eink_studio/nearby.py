"""Find and identify PicPaks (and the C6 test board) using Home Assistant's scanners."""

import asyncio

from bleak import BleakClient, BleakError
from homeassistant.components import bluetooth
from homeassistant.exceptions import HomeAssistantError

from . import protocol as p
from .ble import normalize_uuid
from .stock import PAIRING_HINT, exchange_stock

# Standard Bluetooth Device Information Service: read-only strings a frame may expose.
DEVICE_INFO = {
    "manufacturer": "2A29",
    "model": "2A24",
    "serial": "2A25",
    "hardware": "2A27",
    "firmware": "2A26",
}
COLOURS = ("black", "white", "blue", "red")


async def _device_info(client) -> dict:
    """Read the Device Information Service where the frame has one; missing values are left out."""
    info = {}
    for key, short in DEVICE_INFO.items():
        uuid = normalize_uuid(short)
        if client.services.get_characteristic(uuid) is None:
            continue
        try:
            value = (await client.read_gatt_char(uuid)).decode(errors="replace").strip("\x00 ").strip()
        except (BleakError, OSError, TimeoutError):
            continue
        if value:
            info[key] = value
    return info


def _case_colour(*texts: str | None) -> str | None:
    """A case colour only when the frame itself names one (in its model, name or serial)."""
    words = " ".join(t for t in texts if t).lower().replace("-", " ").replace("_", " ").split()
    return next((c for c in COLOURS if c in words), None)


def kind_of(info) -> str | None:
    return p.device_kind(info.name, info.service_uuids, info.manufacturer_data)


def nearby(hass):
    """Address -> advertisement, for real frames in pairing mode and the C6 test board."""
    return {
        info.address.upper(): info
        for info in bluetooth.async_discovered_service_info(hass, connectable=True)
        if kind_of(info)
    }


async def exchange(hass, address, frame=None, slot=None):
    """Identify a frame and, with `frame`, show that image on it."""
    info = nearby(hass).get(address.upper())
    if not info:
        raise HomeAssistantError(f"The frame is not in reach. {PAIRING_HINT}")
    if kind_of(info) == "studio":
        raise HomeAssistantError("This frame has E-Ink Studio firmware. Connect it to Wi-Fi from Add screen.")
    if kind_of(info) == "frame":
        return await exchange_stock(info, frame, slot)
    return await _exchange_simulator(info, frame)


async def _exchange_simulator(info, frame=None):
    replies = asyncio.Queue()
    image = normalize_uuid(p.CHR_IMAGE)
    control = normalize_uuid(p.CHR_CONTROL)

    async def reply():
        return await asyncio.wait_for(replies.get(), 6)

    try:
        async with asyncio.timeout(100), BleakClient(info.device, timeout=12) as client:
            await client.start_notify(image, lambda _, data: replies.put_nowait(bytes(data)))
            await client.write_gatt_char(control, p.device_version_packet(), response=True)
            identity = p.parse_device_version(await reply())
            if identity["hw_version"] != "C6-SIM":
                raise HomeAssistantError("The board did not identify itself as a C6 simulator")
            identity["kind"] = "simulator"
            identity["device_info"] = await _device_info(client)
            identity["case_color"] = _case_colour(
                identity["device_info"].get("model"), info.name, identity.get("serial")
            )
            if frame is not None:
                if len(frame) != p.FRAME_BYTES:
                    raise HomeAssistantError("Invalid PicPak frame size")
                # Slot 1 is the test screen's display slot on this RAM-only simulator.
                for packet in p.image_packets(1, frame):
                    await client.write_gatt_char(image, packet, response=True)
                await client.write_gatt_char(image, p.md5_packet(1, frame), response=True)
                if p.parse_status(await reply(), 4) != (1, 0):
                    raise HomeAssistantError("The C6 rejected the image checksum")
                await client.write_gatt_char(image, p.display_packet(1), response=True)
                await client.write_gatt_char(image, p.get_display_state_packet(), response=True)
                status = p.parse_display_state(await reply())
                if status["image_id"] != 1 or not status["present"]:
                    raise HomeAssistantError("The C6 did not confirm the display slot")
            return identity
    except (TimeoutError, BleakError, OSError, ValueError, IndexError) as err:
        raise HomeAssistantError("C6 Bluetooth exchange failed. Check proxy range and retry.") from err
