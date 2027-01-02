"""What a frame measured of its battery at its visits, oldest first, kept beside the screen's state.

Every reading has `at` (UTC, ISO), `percent`, `mv` (None before firmware 0.1.9) and `usb`: whether a computer was
on the USB port. A plain charger cannot be told apart from nothing. `moves` counts how often moving the frame woke it
since the visit before (None before firmware 0.1.10). `pins` (None before 0.1.11) is [mV, level, mV, level] of the
chip's pins 0 and 1, to find out whether one tells of a cable: level 0 is held low, 3 held high, 2 loose. `jolt` is
only there when the frame listened for a knock since the visit before, from firmware 0.1.18: the strongest one it
felt, in mg, to find out what a knock on a real frame looks like. Only the last MAX_READINGS are kept: a week at a
visit every five minutes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .storage import _read_json, file_lock, write_json

MAX_READINGS = 2000


def _path(settings: Settings, device_id: str) -> Path:
    return settings.data_dir / "devices" / device_id / "battery.json"


def read(settings: Settings, device_id: str) -> list[dict]:
    readings = _read_json(_path(settings, device_id), [])
    return readings if isinstance(readings, list) else []


def record(
    settings: Settings,
    device_id: str,
    percent: int,
    mv: int | None,
    usb: bool,
    moves: int | None,
    pins: list[int] | None,
    jolt: int | None = None,
) -> None:
    path = _path(settings, device_id)
    with file_lock(path):
        at = datetime.now(timezone.utc).isoformat()
        reading = {"at": at, "percent": percent, "mv": mv, "usb": usb, "moves": moves, "pins": pins}
        if jolt is not None:
            reading["jolt"] = jolt
        write_json(path, [*read(settings, device_id), reading][-MAX_READINGS:])
