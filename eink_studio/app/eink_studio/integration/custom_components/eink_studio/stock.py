"""Talk to a real PicPak that runs its own (stock) firmware, over Home Assistant Bluetooth."""

from __future__ import annotations

import asyncio

from bleak import BleakClient, BleakError
from homeassistant.exceptions import HomeAssistantError

from . import protocol as p
from .ble import normalize_uuid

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

    async def start(self) -> None:
        for channel in (p.CHR_CONTROL, p.CHR_IMAGE):
            joiner = p.Reassembler()

            def received(_sender, data, joiner=joiner) -> None:
                frame = joiner.feed(bytes(data))
                if frame is not None:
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

    def rejected(self) -> bool:
        """Whether something arrived while image packets were still going out."""
        return not self._replies.empty()

    async def ask(self, packet: bytes, reply_type: int, timeout: float = 8) -> bytes:
        while not self._replies.empty():
            self._replies.get_nowait()
        await self.send(packet)
        return await self.reply(reply_type, timeout)


async def _show(session: _Session, client: BleakClient, frame: bytes, slot: int, used: set[int]) -> None:
    """Write the image to our slot and put it on the panel."""
    chunk = p.stock_chunk(getattr(client, "mtu_size", 0) or 0)
    if slot in used:  # only ever our own slot, see choose_slot
        if p.parse_slot_status(await session.ask(p.delete_packet(slot), 0x33), 0x33, slot):
            raise FrameError("The frame did not free the memory for a new image.", slot)
        await asyncio.sleep(0.5)  # the frame needs a moment before the slot can be written again
    for packet in p.image_packets(slot, frame, chunk):
        if session.rejected():
            break
        await session.send(packet)
        await asyncio.sleep(0.015)
    if not session.rejected():
        await session.send(p.md5_packet(slot, frame))
    if p.parse_slot_status(await session.reply(0x05, 15), 0x05, slot):
        raise FrameError("The frame did not accept the image. Try again.", slot)
    if p.parse_slot_status(await session.ask(p.display_packet(slot), 0x37, 40), 0x37, slot):
        raise FrameError("The frame has the image but did not show it. Try again.", slot)


async def exchange_stock(info, frame: bytes | None = None, own_slot: int | None = None) -> dict:
    """Read who the frame is and, with `frame`, show that image. Stored photos are left alone."""
    if frame is not None and len(frame) != p.FRAME_BYTES:
        raise HomeAssistantError("Invalid PicPak frame size")
    slot = None
    try:
        async with asyncio.timeout(100), BleakClient(info.device, timeout=15) as client:
            session = _Session(client)
            await session.start()
            identity = p.parse_stock_info(await session.ask(p.device_version_packet(), 0x08))
            identity.update(kind="frame", device_info={}, case_color=None)
            if frame is not None:
                used = p.parse_slots(await session.ask(p.slots_packet(), 0x31))
                slot = p.choose_slot(used, own_slot)
                await _show(session, client, frame, slot, used)
                identity["slot"] = slot
            return identity
    except p.UnsupportedFrame as err:
        raise FrameError(f"This PicPak could not be used: {err}.", slot) from err
    except (TimeoutError, BleakError, OSError, ValueError) as err:
        raise FrameError(f"Lost contact with the frame. {PAIRING_HINT}", slot) from err
