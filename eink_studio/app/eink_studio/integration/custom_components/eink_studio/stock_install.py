"""Put E-Ink Studio firmware on a PicPak over Bluetooth, next to its original program.

The original program can receive a new one: it writes that to its spare program slot, checks the whole of it,
and only then starts it. Until the last packet nothing changes, so an interrupted transfer does no harm.
"""

from __future__ import annotations

import asyncio
import logging

from bleak import BleakClient, BleakError

from . import protocol as p
from .stock import PAIRING_HINT, FrameError, _Session

_LOGGER = logging.getLogger(__name__)
SLOT_BYTES = 0x180000  # the size of a program slot on a frame as sold
MIN_BATTERY = 40
CHUNKS = (237, 118)  # the most the frame takes, and what images are known to arrive with
FIRST_ANSWER = 60  # the frame empties the slot before it answers
NEXT_ANSWER = 20


class _Refused(Exception):
    """The frame did not take a packet."""


def check_image(image: bytes) -> None:
    if len(image) > SLOT_BYTES or image[:1] != b"\xe9":
        raise FrameError("This firmware does not fit on the frame.")


def check_frame(identity: dict) -> None:
    if not identity["sw_version"].lstrip("vV").startswith("1.1."):
        raise FrameError(f"This is not known to work with firmware {identity['sw_version'] or '(unknown)'}.")
    battery = identity["battery_percent"]
    if battery is None or battery < MIN_BATTERY:
        raise FrameError(f"Charge the frame first: it needs at least {MIN_BATTERY}% battery.")


async def _answer(session: _Session, index: int, timeout: float) -> None:
    got, status = p.parse_install_answer(await session.reply(0x12, timeout))
    if status or got != index:
        raise _Refused(f"packet {index}: answer {got}, status {status}")


async def _send(
    client: BleakClient, session: _Session, image: bytes, version: str, chunk: int, report
) -> None:
    packets = p.ota_data_packets(image, chunk)
    session.forget_replies()
    await session.send(p.ota_start_packet(len(image), version))
    for index, packet in enumerate(packets[:-1]):
        await session.send(packet)
        await _answer(session, index, NEXT_ANSWER if index else FIRST_ANSWER)
        if index % 20 == 0:
            report(state="sending", percent=index * 100 // len(packets))
    report(state="checking", percent=100)
    # No answer to the last packet means it was right: the frame checks everything and restarts.
    try:
        await session.send(packets[-1])
        await _answer(session, len(packets) - 1, 30)
    except (BleakError, OSError):
        if client.is_connected:
            raise
        return
    except TimeoutError:
        if client.is_connected:
            raise _Refused("no restart after the last packet") from None
        return
    raise _Refused("an answer to the last packet")


async def send_firmware(info, image: bytes, version: str, report) -> None:
    """Send it and return when the frame has restarted. `report` hears how far it is."""
    check_image(image)
    session = None
    try:
        async with asyncio.timeout(45 * 60), BleakClient(info.device, timeout=15) as client:
            session = _Session(client)
            await session.start(p.CHR_CONTROL, p.CHR_IMAGE, p.CHR_OTA)
            session.step = "reading its details"
            check_frame(p.parse_stock_info(await session.ask(p.device_version_packet(), 0x08)))
            session.step = "sending the firmware"
            room = (getattr(client, "mtu_size", 0) or 0) - 3 - 7
            chunks = [chunk for chunk in CHUNKS if chunk <= room]
            if not chunks:
                raise p.UnsupportedFrame(f"the Bluetooth connection is too narrow (MTU {room + 10})")
            for chunk in chunks:
                try:
                    await _send(client, session, image, version, chunk, report)
                    return
                except (_Refused, TimeoutError) as err:
                    _LOGGER.warning("Firmware in packets of %s bytes stopped: %s", chunk, repr(err))
                    if chunk == chunks[-1] or not client.is_connected:
                        raise FrameError(
                            "The frame did not accept the firmware. It still has its original program."
                        ) from err
    except p.UnsupportedFrame as err:
        raise FrameError(f"This PicPak could not be used: {err}.") from err
    except (TimeoutError, BleakError, OSError, ValueError) as err:
        step = session.step if session else "connecting"
        _LOGGER.warning("Installing firmware failed while %s: %s", step, repr(err))
        raise FrameError(
            f"Lost contact with the frame while {step}. It still has its original program. {PAIRING_HINT}"
        ) from err
