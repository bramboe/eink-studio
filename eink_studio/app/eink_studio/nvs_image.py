"""The small settings area a frame starts with: one ESP-IDF NVS page that holds the frame's serial number.

Layout: https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/api-reference/storage/nvs_flash.html
"""

import struct
import zlib

NVS_SIZE = 0x6000
_PAGE, _ENTRY = 4096, 32


def _crc(data: bytes) -> int:
    return zlib.crc32(data, 0xFFFFFFFF)


def _entry(space: int, kind: int, span: int, key: str, data: bytes) -> bytes:
    head = struct.pack("<BBBB", space, kind, span, 0xFF)
    tail = key.encode().ljust(16, b"\0") + data.ljust(8, b"\xff")
    return head + struct.pack("<I", _crc(head + tail)) + tail


def nvs_with_serial(serial: str | None) -> bytes:
    """Empty settings, with only `serial` in the firmware's own space when it is known."""
    if not serial:
        return b"\xff" * NVS_SIZE
    text = serial.encode("ascii") + b"\0"
    if len(text) > _ENTRY:
        raise ValueError("Serial number too long")
    value = struct.pack("<HHI", len(text), 0xFFFF, _crc(text))
    entries = _entry(0, 0x01, 1, "studio", b"\x01") + _entry(1, 0x21, 2, "serial", value)
    entries += text.ljust(_ENTRY, b"\xff")
    head = struct.pack("<IB", 0, 0xFE) + b"\xff" * 19  # page number, format version
    page = struct.pack("<I", 0xFFFFFFFE) + head + struct.pack("<I", _crc(head))
    used = 0
    for index in range(len(entries) // _ENTRY):
        used |= 0b01 << (2 * index)  # a written entry clears the low bit of its pair
    page += ((1 << 256) - 1 ^ used).to_bytes(32, "little") + entries
    return page.ljust(NVS_SIZE, b"\xff")
