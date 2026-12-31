"""What the app adds to the image of a frame: the battery icon and the border of the child lock, then the turn for a
frame that hangs upside down.

frame_server.py and ahead.py both use it. They have to agree to the byte, because a frame knows an image by that.
"""

from __future__ import annotations

from . import child_lock, low_battery
from .render import FRAME_BYTES, upside_down
from .render import battery_icon, lock_border
from .render.shades import shades_upside_down


def marks(device: dict) -> list[str]:
    """What is on the image now, so that it is made again when that changes."""
    return ["battery"] * low_battery.shown(device) + ["child lock"] * child_lock.shown(device)


def marked(device: dict, frame: bytes) -> bytes:
    if low_battery.shown(device):
        frame = battery_icon.with_battery(frame, device["settings"].get("orientation") == "portrait")
    return lock_border.with_border(frame) if child_lock.shown(device) else frame


def turned(device: dict, frame: bytes) -> bytes:
    """This firmware does not turn the image itself, so an upside-down frame gets it turned."""
    if not device["settings"]["rotate_180"]:
        return frame
    return upside_down(frame) if len(frame) == FRAME_BYTES else shades_upside_down(frame)


def on_preview(device: dict, png: bytes) -> bytes:
    if low_battery.shown(device):
        png = battery_icon.on_preview(png)
    return lock_border.on_preview(png) if child_lock.shown(device) else png
