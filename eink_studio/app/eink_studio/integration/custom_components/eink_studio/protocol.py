"""PicPak V0.5.0 stock BLE frame builders and parsers (reference/ble-protocol.md).

Pure Python, no Home Assistant imports, so it can be unit-tested standalone.
Builders marked [ref] follow the reference byte for byte; parsers for
responses whose layout the reference does not document follow the C6
simulator's [sim] layout and are not verified against a real frame.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

FRAME_BYTES = 30000
CHUNK = 200  # payload bytes per write, like the vendor app
MAX_CHUNK = 236  # data_length < 237

CHR_CONTROL = "FF01"
CHR_IMAGE = "FF02"
CHR_OTA = "FF03"


def _frame(type_: int, payload: bytes = b"") -> bytes:
    return bytes([0xAA, type_]) + payload + b"\xff"


def _u16(value: int) -> bytes:
    return value.to_bytes(2, "little")


# ---------- builders [ref] ----------


def image_packets(image_id: int, data: bytes, chunk: int = CHUNK) -> list[bytes]:
    """AA 01 | id(u16) | idx(u8) | is_last(u8) | len(u16) | chunk | FF."""
    if not 1 <= image_id <= 700:
        raise ValueError("image_id must be 1..700")
    if not 1 <= chunk <= MAX_CHUNK:
        raise ValueError("chunk must be 1..236")
    count = -(-len(data) // chunk)
    if count > 256:
        raise ValueError("too many packets for a u8 index")
    packets = []
    for idx in range(count):
        part = data[idx * chunk : (idx + 1) * chunk]
        last = 1 if idx == count - 1 else 0
        packets.append(_frame(0x01, _u16(image_id) + bytes([idx, last]) + _u16(len(part)) + part))
    return packets


def md5_packet(image_id: int, data: bytes) -> bytes:
    """AA 04 | id(u16) | 00 | md5[16] | FF."""
    return _frame(0x04, _u16(image_id) + b"\x00" + hashlib.md5(data).digest())


def read_request(image_id: int) -> bytes:
    return _frame(0x03, _u16(image_id))


def delete_packet(image_id: int) -> bytes:
    return _frame(0x32, _u16(image_id))


def display_packet(image_id: int) -> bytes:
    return _frame(0x36, _u16(image_id))


# The parser requires len >= 4, so requests without arguments carry one 00 byte.


def get_all_packet() -> bytes:
    return _frame(0x34, b"\x00")


def get_display_state_packet() -> bytes:
    return _frame(0x38, b"\x00")


def device_version_packet() -> bytes:
    return _frame(0x08, b"\x02")


def capability_packet() -> bytes:
    return _frame(0x09, b"\x00")


def ota_start_packet(size: int, version: str) -> bytes:
    """AA 10 | binsize(u32) | version_str[26] | FF (33 bytes)."""
    ver = version.encode()[:26].ljust(26, b"\x00")
    return _frame(0x10, size.to_bytes(4, "little") + ver)


def ota_data_packets(data: bytes, chunk: int = CHUNK) -> list[bytes]:
    """AA 11 | index(u16) | is_last(u8) | datalen(u8) | data | FF."""
    if not 1 <= chunk <= 237:
        raise ValueError("chunk must be 1..237")
    count = -(-len(data) // chunk)
    return [
        _frame(0x11, _u16(i) + bytes([1 if i == count - 1 else 0, len(part)]) + part)
        for i in range(count)
        for part in [data[i * chunk : (i + 1) * chunk]]
    ]


# ---------- parsers ----------


def split_frame(frame: bytes) -> tuple[int, bytes]:
    """Validate AA … FF framing and return (type, payload)."""
    if len(frame) < 3 or frame[0] != 0xAA or frame[-1] != 0xFF:
        raise ValueError(f"not a PicPak frame: {frame.hex(' ')}")
    return frame[1], frame[2:-1]


@dataclass
class ImageChunk:
    image_id: int
    index: int
    last: bool
    data: bytes


def parse_image_chunk(frame: bytes) -> ImageChunk:
    """Device→app data frame (type 0x02), same layout as an upload packet."""
    type_, p = split_frame(frame)
    if type_ != 0x02 or len(p) < 6:
        raise ValueError("not an image data frame")
    length = int.from_bytes(p[4:6], "little")
    if len(p) != 6 + length:
        raise ValueError("image chunk length mismatch")
    return ImageChunk(int.from_bytes(p[0:2], "little"), p[2], bool(p[3]), p[6 : 6 + length])


def parse_status(frame: bytes, expected_type: int) -> tuple[int, int]:
    """[sim] AA type id(u16) status FF, used by MD5 (0x04) and DELETE (0x32)."""
    type_, p = split_frame(frame)
    if type_ == 0xEE:
        raise ValueError(f"device error 0x{int.from_bytes(p[1:3], 'little'):X} for type 0x{p[0]:02X}")
    if type_ != expected_type or len(p) != 3:
        raise ValueError(f"unexpected response {frame.hex(' ')}")
    return int.from_bytes(p[0:2], "little"), p[2]


def parse_capability(frame: bytes) -> dict:
    """14-byte capability response; [sim] field order."""
    type_, p = split_frame(frame)
    if type_ != 0x09 or len(frame) != 14:
        raise ValueError("not a capability response")
    return {
        "legacy": p[0],
        "max_images": int.from_bytes(p[1:3], "little"),
        "att": int.from_bytes(p[3:5], "little"),
        "flags": int.from_bytes(p[5:7], "little"),
    }


def parse_device_version(frame: bytes) -> dict:
    """[sim] AA 08 bat_mv(u16) pct hwlen hw swlen sw snlen sn FF."""
    type_, p = split_frame(frame)
    if type_ != 0x08 or len(p) < 3:
        raise ValueError("not a device-version response")
    out = {"battery_mv": int.from_bytes(p[0:2], "little"), "battery_percent": p[2]}
    pos = 3
    for key in ("hw_version", "sw_version", "serial"):
        length = p[pos]
        out[key] = p[pos + 1 : pos + 1 + length].decode(errors="replace")
        pos += 1 + length
    return out


def parse_bitmap(frame: bytes) -> list[int]:
    """[sim] AA 34 bitmap[88] FF -> sorted image ids present."""
    type_, p = split_frame(frame)
    if type_ != 0x34:
        raise ValueError("not a GET-ALL response")
    return [i * 8 + b + 1 for i, byte in enumerate(p) for b in range(8) if byte & (1 << b)]


def parse_display_state(frame: bytes) -> dict:
    """7 bytes: [sim] AA 38 id(u16) busy present FF."""
    type_, p = split_frame(frame)
    if type_ != 0x38 or len(frame) != 7:
        raise ValueError("not a display-state response")
    return {"image_id": int.from_bytes(p[0:2], "little"), "busy": bool(p[2]), "present": bool(p[3])}


def parse_ota_ack(frame: bytes) -> tuple[int, int]:
    """[sim] AA 1F index(u16) status FF."""
    type_, p = split_frame(frame)
    if type_ != 0x1F or len(p) != 3:
        raise ValueError("not an OTA ACK")
    return int.from_bytes(p[0:2], "little"), p[2]


# ---------- read-only probe (safe on a real frame) ----------

# Only getters from reference/ble-protocol.md: DEVICE VERSION, CAPABILITY, GET STATE, GET-ALL,
# GET DISPLAY-STATE. Nothing here writes an image, a name, a config, or OTA data.
READ_ONLY_TYPES = frozenset({0x08, 0x09, 0x30, 0x34, 0x38})


def get_state_packet() -> bytes:
    return _frame(0x30, b"\x00")


def assert_read_only(packet: bytes) -> None:
    """Refuse anything that is not a short getter, so the probe can never change a frame."""
    type_, payload = split_frame(packet)
    if type_ not in READ_ONLY_TYPES or len(payload) > 1:
        raise ValueError(f"refusing to send a non-read-only command: {packet.hex(' ')}")
    if type_ == 0x08 and payload != b"\x02":
        raise ValueError("DEVICE VERSION is only sent with cmd 2 (read)")


def probe_requests() -> list[tuple[str, bytes]]:
    """The probe's command list, in order. Every packet passes assert_read_only."""
    requests = [
        ("capability", capability_packet()),
        ("device_version", device_version_packet()),
        ("get_state", get_state_packet()),
        ("get_all", get_all_packet()),
        ("display_state", get_display_state_packet()),
    ]
    for _, packet in requests:
        assert_read_only(packet)
    return requests


_PROBE_PARSERS = {
    "capability": parse_capability,
    "device_version": parse_device_version,
    "get_all": parse_bitmap,
    "display_state": parse_display_state,
}


def describe_reply(name: str, frame: bytes) -> dict:
    """Raw bytes always; a parsed view when the [sim] layout happens to fit (unverified on real frames)."""
    out: dict = {"raw": frame.hex(" ")}
    parser = _PROBE_PARSERS.get(name)
    if parser is not None:
        try:
            parsed = parser(frame)
            out["parsed"] = {"images": parsed} if isinstance(parsed, list) else parsed
        except ValueError as err:
            out["parse_note"] = str(err)
    return out


# ---------- real frames with stock firmware (V1.1.x) ----------
#
# Layouts follow the MIT-licensed notes of picpak-ble (https://github.com/akx/picpak-ble,
# PROTOCOL.md). They differ from the V0.5.0 reference above: device commands go to FF02, slot
# commands to FF01, and a reply carries its own type (request type + 1) for slot commands.

PICPAK_COMPANY_ID = 0xFFFF
PICPAK_ADVERTISEMENT = b"PicPak"
SIMULATOR_NAME = "PICPAK-C6-SIM"
STOCK_SLOTS = 500
_SERVICE_UUID = "0000ff00-0000-1000-8000-00805f9b34fb"
# A frame with E-Ink Studio firmware, while it shows its setup code.
SETUP_SERVICE = "8f3be100-6c1e-4d52-9a07-e1c55f2d10a0"
SETUP_SESSION = "8f3be101-6c1e-4d52-9a07-e1c55f2d10a0"
SETUP_REQUEST = "8f3be102-6c1e-4d52-9a07-e1c55f2d10a0"
# The same frame when it checks in over Bluetooth, see bluetooth_visits.py.
VISIT_SERVICE = "8f3be200-6c1e-4d52-9a07-e1c55f2d10a0"
VISIT_OUT = "8f3be201-6c1e-4d52-9a07-e1c55f2d10a0"
VISIT_IN = "8f3be202-6c1e-4d52-9a07-e1c55f2d10a0"


class UnsupportedFrame(ValueError):
    """The frame answered in a way this protocol version does not describe."""


def device_kind(name: str | None, service_uuids, manufacturer_data) -> str | None:
    """'simulator' for the C6 test board, 'frame' for a PicPak as sold, 'studio' for one with our firmware.

    FF00 alone says nothing: battery packs use the same service. A real frame names itself, in its
    manufacturer data or its Bluetooth name.
    """
    services = {str(u).lower() for u in service_uuids or ()}
    if SETUP_SERVICE in services:
        return "studio"
    if _SERVICE_UUID not in services:
        return None
    if name == SIMULATOR_NAME:
        return "simulator"
    advertised = bytes((manufacturer_data or {}).get(PICPAK_COMPANY_ID, b""))
    if advertised.startswith(PICPAK_ADVERTISEMENT) or (name or "").strip().lower() == "picpak":
        return "frame"
    return None


def stock_name(address: str) -> str:
    """Real frames all call themselves PicPak; the end of the address tells them apart."""
    return f"PicPak {address.upper()[-5:]}"


def stock_channel(type_: int) -> str:
    """The characteristic a stock frame expects a command on."""
    if type_ in (0x10, 0x11):
        return CHR_OTA
    return CHR_IMAGE if 0x06 <= type_ <= 0x0B else CHR_CONTROL


def slots_packet() -> bytes:
    return _frame(0x30, b"\x00")


def _text(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode(errors="replace").strip()


def parse_stock_info(frame: bytes) -> dict:
    """AA 08 battery(u8) images(u16) hw[10] sw[10] serial[30] FF."""
    type_, p = split_frame(frame)
    if type_ != 0x08 or len(p) < 53:
        raise UnsupportedFrame("unexpected device info")
    return {
        "battery_percent": p[0] if p[0] <= 100 else None,
        "stored_images": int.from_bytes(p[1:3], "little"),
        "hw_version": _text(p[3:13]),
        "sw_version": _text(p[13:23]),
        "serial": _text(p[23:53]),
    }


def parse_slots(frame: bytes) -> set[int]:
    """AA 31 + one byte per slot (01 = holds an image) FF -> the slots in use, counted from 1."""
    type_, p = split_frame(frame)
    if type_ != 0x31 or len(p) != STOCK_SLOTS:
        raise UnsupportedFrame("unexpected slot list")
    return {i + 1 for i, used in enumerate(p) if used}


def parse_install_answer(frame: bytes) -> tuple[int, int]:
    """AA 12 index(u16) status FF, after each firmware packet but the last; 0 is success. Seen in V1.1.20."""
    type_, p = split_frame(frame)
    if type_ != 0x12 or len(p) != 3:
        raise UnsupportedFrame(f"unexpected reply {frame[:8].hex(' ')}")
    return int.from_bytes(p[0:2], "little"), p[2]


def parse_slot_status(frame: bytes, expected_type: int, slot: int) -> int:
    """AA type slot(u16) status … FF for upload (05), erase (33) and display (37); 0 is success."""
    type_, p = split_frame(frame)
    if type_ != expected_type or len(p) < 3 or int.from_bytes(p[0:2], "little") != slot:
        raise UnsupportedFrame(f"unexpected reply {frame[:8].hex(' ')}")
    return p[2]


def choose_slot(used: set[int], own: int | None) -> int:
    """The slot to write: the one this app wrote before, else the highest free one.

    A slot that holds someone's photo and is not ours is never chosen.
    """
    if own is not None and 1 <= own <= STOCK_SLOTS:
        return own
    free = next((slot for slot in range(STOCK_SLOTS, 0, -1) if slot not in used), None)
    if free is None:
        raise UnsupportedFrame("the frame's memory is full")
    return free


def stock_chunk(mtu: int) -> int:
    """Image bytes per write: the fewest that fit the u8 packet index, as picpak-ble sends them."""
    smallest = -(-FRAME_BYTES // 255)
    if mtu >= smallest + 12:
        return smallest
    raise UnsupportedFrame(f"the Bluetooth connection is too narrow (MTU {mtu})")


class Reassembler:
    """Joins notifications of one characteristic into whole AA … FF frames."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> bytes | None:
        if data[:1] == b"\xaa":
            self._buffer.clear()
        self._buffer.extend(data)
        if len(self._buffer) < 3 or self._buffer[0] != 0xAA or self._buffer[-1] != 0xFF:
            return None
        frame = bytes(self._buffer)
        self._buffer.clear()
        return frame
