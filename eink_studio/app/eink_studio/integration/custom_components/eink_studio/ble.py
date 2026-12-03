"""Short-lived GATT operations routed through Home Assistant Bluetooth."""

from __future__ import annotations

import asyncio
import os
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
        "payload": frame[ECHO_HEADER_LEN : ECHO_HEADER_LEN + length],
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


async def async_protocol_test(
    hass: HomeAssistant,
    address: str,
    frame: bytes,
    *,
    image_id: int = 1,
    ota_bytes: int = 1000,
    keep_image: bool = False,
) -> dict:
    """Run a full V0.5.0 protocol round trip against a protocol simulator.

    One connection: capability, device version, upload + MD5 commit, GET-ALL,
    read-back and byte compare, DISPLAY + display state, a simulated OTA run,
    and DELETE. Each step is reported; the run stops at the first failure.
    """
    from . import protocol as p  # local import keeps ble.py importable alone

    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        reason = bluetooth.async_address_reachability_diagnostics(
            hass, address, bluetooth.BluetoothReachabilityIntent.CONNECTION
        )
        raise HomeAssistantError(f"PicPak BLE device is unreachable: {reason}")

    loop = asyncio.get_running_loop()
    queues = {c: asyncio.Queue() for c in (p.CHR_CONTROL, p.CHR_IMAGE, p.CHR_OTA)}
    uuids = {c: normalize_uuid(c) for c in queues}
    steps: list[dict] = []
    report = {"ok": False, "steps": steps}

    def _handler(chr_name):
        def _cb(_sender, data: bytearray) -> None:
            queues[chr_name].put_nowait(bytes(data))

        return _cb

    async def _next(chr_name: str, timeout: float = 5.0) -> bytes:
        return await asyncio.wait_for(queues[chr_name].get(), timeout)

    def _drain() -> None:
        for q in queues.values():
            while not q.empty():
                q.get_nowait()

    async def _step(name: str, coro):
        started = loop.time()
        try:
            detail = await coro
        except (ValueError, asyncio.TimeoutError, BleakError, OSError) as err:
            steps.append({"step": name, "ok": False, "error": str(err) or type(err).__name__})
            raise _StepFailed from err
        steps.append(
            {"step": name, "ok": True, "ms": round((loop.time() - started) * 1000), **(detail or {})}
        )

    try:
        async with BleakClient(ble_device, timeout=12) as client:
            for chr_name, char_uuid in uuids.items():
                await client.start_notify(char_uuid, _handler(chr_name))
            write = client.write_gatt_char

            async def capability():
                await write(uuids[p.CHR_CONTROL], p.capability_packet(), response=True)
                return p.parse_capability(await _next(p.CHR_IMAGE))

            async def device_version():
                await write(uuids[p.CHR_CONTROL], p.device_version_packet(), response=True)
                info = p.parse_device_version(await _next(p.CHR_IMAGE))
                # This test uploads, deletes and sends OTA data. Never run it on a real frame.
                if info.get("hw_version") != "C6-SIM":
                    raise ValueError(
                        "refusing to continue: this is not the C6 simulator. "
                        "Use eink_studio.ble_probe on a real PicPak (read-only)."
                    )
                return info

            async def upload():
                packets = p.image_packets(image_id, frame)
                for packet in packets:
                    await write(uuids[p.CHR_IMAGE], packet, response=True)
                await write(uuids[p.CHR_IMAGE], p.md5_packet(image_id, frame), response=True)
                got_id, status = p.parse_status(await _next(p.CHR_IMAGE), 0x04)
                if got_id != image_id or status != 0:
                    raise ValueError(f"MD5 commit status {status} for image {got_id}")
                return {"packets": len(packets), "bytes": len(frame)}

            async def get_all():
                await write(uuids[p.CHR_IMAGE], p.get_all_packet(), response=True)
                ids = p.parse_bitmap(await _next(p.CHR_IMAGE))
                if image_id not in ids:
                    raise ValueError(f"image {image_id} missing from {ids}")
                return {"image_ids": ids}

            async def read_back():
                await write(uuids[p.CHR_IMAGE], p.read_request(image_id), response=True)
                parts, expected_index = [], 0
                while True:
                    chunk = p.parse_image_chunk(await _next(p.CHR_IMAGE))
                    if chunk.index != expected_index % 256:
                        raise ValueError(f"read-back packet {chunk.index}, expected {expected_index}")
                    parts.append(chunk.data)
                    expected_index += 1
                    if chunk.last:
                        break
                data = b"".join(parts)
                if data != frame:
                    raise ValueError(f"read-back differs ({len(data)} bytes)")
                return {"packets": expected_index, "identical": True}

            async def display():
                await write(uuids[p.CHR_IMAGE], p.display_packet(image_id), response=True)
                await write(uuids[p.CHR_IMAGE], p.get_display_state_packet(), response=True)
                state = p.parse_display_state(await _next(p.CHR_IMAGE))
                if state["image_id"] != image_id:
                    raise ValueError(f"display state {state}")
                return state

            async def ota():
                payload = os.urandom(ota_bytes)
                await write(
                    uuids[p.CHR_OTA], p.ota_start_packet(len(payload), "V0.0.0-sim-test"), response=True
                )
                packets = p.ota_data_packets(payload)
                for index, packet in enumerate(packets):
                    await write(uuids[p.CHR_OTA], packet, response=True)
                    ack_index, status = p.parse_ota_ack(await _next(p.CHR_OTA))
                    if ack_index != index or status != 0:
                        raise ValueError(f"OTA ACK {ack_index} status {status} for packet {index}")
                return {"packets": len(packets), "bytes": len(payload), "installed": False}

            async def delete():
                await write(uuids[p.CHR_CONTROL], p.delete_packet(image_id), response=True)
                got_id, status = p.parse_status(await _next(p.CHR_CONTROL), 0x32)
                if got_id != image_id or status != 0:
                    raise ValueError(f"DELETE status {status} for image {got_id}")
                return None

            plan = [
                ("capability", capability),
                ("device_version", device_version),
                ("upload", upload),
                ("get_all", get_all),
                ("read_back", read_back),
                ("display", display),
                ("ota_simulated", ota),
            ]
            if not keep_image:
                plan.append(("delete", delete))
            try:
                for name, fn in plan:
                    _drain()
                    await _step(name, fn())
            except _StepFailed:
                return report
    except (BleakError, asyncio.TimeoutError, OSError) as err:
        raise HomeAssistantError(f"BLE protocol test failed: {err}") from err

    report["ok"] = True
    return report


class _StepFailed(Exception):
    """Internal: a protocol test step failed and was recorded."""


PICPAK_SERVICE = normalize_uuid("FF00")


def async_scan(hass: HomeAssistant) -> list[dict]:
    """Bluetooth devices that look like a PicPak: the FF00 service, or 'picpak' in the name."""
    seen = []
    for info in bluetooth.async_discovered_service_info(hass, connectable=False):
        uuids = [u.lower() for u in info.service_uuids]
        name = info.name or ""
        if PICPAK_SERVICE not in uuids and "picpak" not in name.lower():
            continue
        seen.append(
            {
                "address": info.address,
                "name": name,
                "rssi": info.rssi,
                "connectable": info.connectable,
                "source": info.source,
                "service_uuids": info.service_uuids,
                "manufacturer_data": {str(k): bytes(v).hex(" ") for k, v in info.manufacturer_data.items()},
                "service_data": {k: bytes(v).hex(" ") for k, v in info.service_data.items()},
            }
        )
    return sorted(seen, key=lambda row: -(row["rssi"] or -999))


async def async_probe(hass: HomeAssistant, address: str, *, wait: float = 4.0) -> dict:
    """Read-only look at a frame: GATT layout, readable characteristics and the stock getters.

    Never writes images, names, config or OTA data: every command passes
    protocol.assert_read_only before it is sent."""
    from . import protocol as p  # local import keeps ble.py importable alone

    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        reason = bluetooth.async_address_reachability_diagnostics(
            hass, address, bluetooth.BluetoothReachabilityIntent.CONNECTION
        )
        raise HomeAssistantError(f"PicPak BLE device is unreachable: {reason}")

    report: dict = {
        "address": address,
        "name": ble_device.name,
        "services": [],
        "reads": {},
        "commands": [],
        "note": "Read-only probe. Parsed fields use the simulator's [sim] layout and are unverified "
        "on real frames; the raw bytes are what counts.",
    }
    replies: asyncio.Queue = asyncio.Queue()
    try:
        async with BleakClient(ble_device, timeout=15) as client:
            for service in client.services:
                chars = []
                for char in service.characteristics:
                    chars.append({"uuid": char.uuid, "properties": list(char.properties)})
                    if "read" in char.properties:
                        try:
                            value = await asyncio.wait_for(client.read_gatt_char(char.uuid), wait)
                            report["reads"][char.uuid] = bytes(value[:64]).hex(" ")
                        except (BleakError, TimeoutError, OSError) as err:
                            report["reads"][char.uuid] = f"read failed: {err or type(err).__name__}"
                report["services"].append({"uuid": service.uuid, "characteristics": chars})

            control = normalize_uuid(p.CHR_CONTROL)
            if client.services.get_characteristic(control) is None:
                report["commands_skipped"] = "No FF01 control characteristic: not the stock PicPak protocol."
                return report
            for chr_name in (p.CHR_CONTROL, p.CHR_IMAGE):
                char = client.services.get_characteristic(normalize_uuid(chr_name))
                if char is not None and ({"notify", "indicate"} & set(char.properties)):
                    await client.start_notify(
                        char.uuid, lambda _s, data, c=chr_name: replies.put_nowait((c, bytes(data)))
                    )

            for name, packet in p.probe_requests():
                p.assert_read_only(packet)  # belt and braces: never send anything else
                while not replies.empty():
                    replies.get_nowait()
                entry: dict = {"command": name, "sent": packet.hex(" "), "replies": []}
                try:
                    await client.write_gatt_char(control, packet, response=True)
                    chr_name, frame = await asyncio.wait_for(replies.get(), wait)
                    entry["replies"].append({"on": chr_name, **p.describe_reply(name, frame)})
                    # Some answers come in more than one notification; collect briefly.
                    while True:
                        chr_name, frame = await asyncio.wait_for(replies.get(), 0.6)
                        entry["replies"].append({"on": chr_name, **p.describe_reply(name, frame)})
                except TimeoutError:
                    if not entry["replies"]:
                        entry["error"] = "no reply"
                except (BleakError, OSError) as err:
                    entry["error"] = str(err) or type(err).__name__
                report["commands"].append(entry)
    except (BleakError, TimeoutError, OSError) as err:
        raise HomeAssistantError(f"BLE probe of {address} failed: {err or type(err).__name__}") from err
    return report
