"""Put a frame with E-Ink Studio firmware on Wi-Fi, over encrypted Bluetooth.

This is a web view and not a service: Home Assistant can keep service calls, with everything in them, in its
history. Nothing here logs or stores the Wi-Fi password.
"""

from __future__ import annotations

import asyncio
import logging

from bleak import BleakClient, BleakError
from homeassistant.components import bluetooth
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.network import async_get_source_ip

from . import protocol as p
from .secure_setup import SecureSession, SetupError, encode_join, problem_with, read_answer

_LOGGER = logging.getLogger(__name__)
FRAME_PORT = 8766
# After the code was right the frame hangs up to say so on its panel, which takes about half a minute.
AWAY_FOR = 75
_busy: set[str] = set()


class _Failed(Exception):
    """Something the user can act on: the message, and the field it is about."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


class _Stale(Exception):
    """The services Home Assistant remembers are those of the firmware the frame had before."""


async def _ask(client: BleakClient, channel: str, data: bytes) -> bytes:
    await client.write_gatt_char(channel, data, response=True)
    return bytes(await client.read_gatt_char(channel))


async def _open(client: BleakClient, code: str) -> SecureSession:
    if client.services.get_characteristic(p.SETUP_SESSION) is None:
        raise _Stale
    session = await asyncio.to_thread(SecureSession, code)
    try:
        answer = await _ask(client, p.SETUP_SESSION, session.hello())
    except BleakError as err:
        raise _Failed("The frame made a new code. Wait until it shows one, then enter that.", "code") from err
    proof = await asyncio.to_thread(session.prove, answer)
    try:
        answer = await _ask(client, p.SETUP_SESSION, proof)
    except BleakError as err:
        if not client.is_connected:
            raise
        raise _Failed("That is not the code on the frame.", "code") from err
    session.finish(answer)
    return session


async def _request(client: BleakClient, session: SecureSession, payload: bytes) -> dict:
    return read_answer(session.decrypt(await _ask(client, p.SETUP_REQUEST, session.encrypt(payload))))


async def _until(client: BleakClient, session: SecureSession, seconds: float, *steps: str) -> dict:
    """Ask how it is going until the frame reaches one of these steps."""
    async with asyncio.timeout(seconds):
        while True:
            answer = await _request(client, session, b'{"op":"status"}')
            if answer["step"] in steps:
                return answer
            await asyncio.sleep(0.7)


async def _talk(client: BleakClient, payload: dict) -> dict:
    session = await _open(client, payload["code"])
    if payload.get("ssid") is None:
        first = await _request(client, session, b'{"op":"status"}')
        await _request(client, session, b'{"op":"scan"}')
        answer = await _until(client, session, 20, "scanned", "failed")
        return {"networks": answer["networks"], "version": first["version"], "battery": first["battery"]}
    answer = await _request(
        client, session, encode_join(payload["ssid"], payload["password"], payload["server"])
    )
    if not answer["refused"]:
        answer = await _until(client, session, 75, "done", "failed")
    if answer["step"] != "done":
        message, field = problem_with(answer, payload["server"])
        raise _Failed(message, field)
    return {"connected": True}


async def _exchange(hass, address: str, payload: dict) -> dict:
    """Do one step. Only reaching the frame is tried again; nothing that was asked is asked twice."""
    until = asyncio.get_running_loop().time() + (AWAY_FOR if payload.get("ssid") is not None else 0)
    while True:
        reached: list[bool] = []
        try:
            return await _visit(hass, address, payload, reached)
        except (_Failed, BleakError, TimeoutError):
            if reached or asyncio.get_running_loop().time() >= until:
                raise
        await asyncio.sleep(2)


async def _visit(hass, address: str, payload: dict, reached: list[bool]) -> dict:
    for attempt in (1, 2):
        info = next(
            (
                i
                for i in bluetooth.async_discovered_service_info(hass, connectable=True)
                if i.address.upper() == address
                and p.device_kind(i.name, i.service_uuids, i.manufacturer_data) == "studio"
            ),
            None,
        )
        if info is None:
            raise _Failed("The frame is not in reach. Press its button and keep it near a Bluetooth proxy.")
        async with asyncio.timeout(120), BleakClient(info.device, timeout=15) as client:
            reached.append(True)
            try:
                return await _talk(client, payload)
            except _Stale:
                clear = getattr(client, "clear_cache", None)
                if attempt == 2 or clear is None:
                    raise _Failed(
                        "The frame did not offer its setup. Press its button and try again."
                    ) from None
                await clear()
        await asyncio.sleep(1)
    raise AssertionError("unreachable")


def _valid(payload) -> dict | None:
    if not isinstance(payload, dict):
        return None
    texts = {"address": 17, "code": 6, "ssid": 32, "password": 64, "server": 127}
    for key, limit in texts.items():
        value = payload.get(key)
        if value is None and key in ("ssid", "password", "server"):
            continue
        if not isinstance(value, str) or len(value.encode()) > limit:
            return None
    if len(payload["code"]) != 6 or not (payload["code"].isascii() and payload["code"].isdigit()):
        return None
    if payload.get("ssid") is not None and (payload.get("password") is None or not payload.get("server")):
        return None
    return payload


class FrameSetupView(HomeAssistantView):
    """POST {address, code}: the networks the frame sees. With ssid, password and server too: connect it."""

    url = "/api/eink_studio/frame_setup"
    name = "api:eink_studio:frame_setup"

    def __init__(self, hass) -> None:
        self._hass = hass

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json({"error": "Only an administrator can set up a frame."}, 403)
        try:
            payload = _valid(await request.json())
        except ValueError:
            payload = None
        if payload is None:
            return self.json({"error": "Incomplete request."}, 400)
        address = payload["address"].upper()
        if address in _busy:
            return self.json({"error": "This frame is still busy with the previous step. Wait a moment."})
        _busy.add(address)
        try:
            result = await _exchange(self._hass, address, payload)
            if "networks" in result:
                result["server"] = f"http://{await async_get_source_ip(self._hass)}:{FRAME_PORT}"
            return self.json(result)
        except _Failed as err:
            return self.json({"error": str(err), "field": err.field})
        except (TimeoutError, BleakError, OSError, SetupError) as err:
            _LOGGER.warning("Setup of a frame stopped: %s", type(err).__name__)
            return self.json(
                {"error": "Lost contact with the frame. Keep it near a Bluetooth proxy and try again."}
            )
        finally:
            _busy.discard(address)
