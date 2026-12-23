"""Talk to a real PicPak that runs its own (stock) firmware, over Home Assistant Bluetooth."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from bleak import BleakClient, BleakError
from homeassistant.exceptions import HomeAssistantError

from . import protocol as p
from .ble import normalize_uuid

_LOGGER = logging.getLogger(__name__)

PAIRING_HINT = "Hold the round button for about 3 seconds until the light is on, then try again."


class FrameError(HomeAssistantError):
    """A failed exchange, with the slot that may have been written so it can be reused."""

    def __init__(self, message: str, slot: int | None = None) -> None:
        super().__init__(message)
        self.slot = slot


class _Session:
    """One connection: sends a command on the right characteristic and waits for its reply."""

    def __init__(self, client: BleakClient) -> None:
        self._client = client
        self._replies: asyncio.Queue[bytes] = asyncio.Queue()
        self.step = "connecting"  # what was going on, for when it fails
        self.seen: list[str] = []  # the start of every reply, for the log
        self.upload_answered = False

    async def start(self, *channels: str) -> None:
        for channel in channels:
            joiner = p.Reassembler()

            def received(_sender, data, joiner=joiner) -> None:
                frame = joiner.feed(bytes(data))
                if frame is not None:
                    self.seen.append(frame[:8].hex(" "))
                    self.upload_answered = self.upload_answered or frame[1] == 0x05
                    self._replies.put_nowait(frame)

            await self._client.start_notify(normalize_uuid(channel), received)

    async def send(self, packet: bytes) -> None:
        await self._client.write_gatt_char(normalize_uuid(p.stock_channel(packet[1])), packet, response=True)

    async def reply(self, type_: int, timeout: float) -> bytes:
        """The next frame of this type; other frames are unrelated and skipped."""
        async with asyncio.timeout(timeout):
            while True:
                frame = await self._replies.get()
                if frame[1] == type_:
                    return frame

    def forget_replies(self) -> None:
        while not self._replies.empty():
            self._replies.get_nowait()

    async def ask(self, packet: bytes, reply_type: int, timeout: float = 8) -> bytes:
        self.forget_replies()
        await self.send(packet)
        return await self.reply(reply_type, timeout)


@asynccontextmanager
async def connected(device, *channels: str):
    """Yield (client, session) with the frame listening on these channels.

    Home Assistant and the Bluetooth proxies remember what a frame offers. After a change of firmware,
    such as going back to the original, that list is of the other firmware: forget it and connect again.
    """
    channels = channels or (p.CHR_CONTROL, p.CHR_IMAGE)
    for attempt in (1, 2):
        async with BleakClient(device, timeout=15) as client:
            offered = client.services
            known = all(offered.get_characteristic(normalize_uuid(channel)) for channel in channels)
            clear = getattr(client, "clear_cache", None)
            if known or attempt == 2 or clear is None:
                session = _Session(client)
                await session.start(*channels)
                yield client, session
                return
            _LOGGER.info("The remembered services are not those of the original firmware; reading them again")
            await clear()
        await asyncio.sleep(1)


async def _show(session: _Session, client: BleakClient, frame: bytes, slot: int, used: set[int]) -> None:
    """Write the image to our slot and put it on the panel."""
    chunk = p.stock_chunk(getattr(client, "mtu_size", 0) or 0)
    session.step = "making room for the image"
    if slot in used:  # only ever our own slot, see choose_slot
        if p.parse_slot_status(await session.ask(p.delete_packet(slot), 0x33), 0x33, slot):
            raise FrameError("The frame did not free the memory for a new image.", slot)
        await asyncio.sleep(0.5)  # the frame needs a moment before the slot can be written again
    session.step = "sending the image"
    for packet in p.image_packets(slot, frame, chunk):
        if session.upload_answered:  # refused early; any other message says nothing about the upload
            break
        await session.send(packet)
        await asyncio.sleep(0.015)
    if not session.upload_answered:
        await session.send(p.md5_packet(slot, frame))
    session.step = "checking the image"
    if p.parse_slot_status(await session.reply(0x05, 15), 0x05, slot):
        raise FrameError("The frame did not accept the image. Try again.", slot)
    session.step = "showing the image"
    if p.parse_slot_status(await session.ask(p.display_packet(slot), 0x37, 40), 0x37, slot):
        raise FrameError("The frame has the image but did not show it. Try again.", slot)


async def exchange_stock(info, frame: bytes | None = None, own_slot: int | None = None) -> dict:
    """Read who the frame is and, with `frame`, show that image. Stored photos are left alone."""
    if frame is not None and len(frame) != p.FRAME_BYTES:
        raise HomeAssistantError("Invalid PicPak frame size")
    slot = None
    session = None
    try:
        async with asyncio.timeout(150), connected(info.device) as (client, session):
            session.step = "reading its details"
            identity = p.parse_stock_info(await session.ask(p.device_version_packet(), 0x08))
            identity.update(kind="frame", device_info={}, case_color=None)
            if frame is not None:
                session.step = "reading its memory"
                used = p.parse_slots(await session.ask(p.slots_packet(), 0x31))
                slot = p.choose_slot(used, own_slot)
                await _show(session, client, frame, slot, used)
                identity["slot"] = slot
            return identity
    except p.UnsupportedFrame as err:
        raise FrameError(f"This PicPak could not be used: {err}.", slot) from err
    except (TimeoutError, BleakError, OSError, ValueError) as err:
        step = session.step if session else "connecting"
        _LOGGER.warning(
            "PicPak exchange failed while %s: %s; replies: %s",
            step,
            repr(err),
            session.seen[-10:] if session else [],
        )
        raise FrameError(f"Lost contact with the frame while {step}. {PAIRING_HINT}", slot) from err
