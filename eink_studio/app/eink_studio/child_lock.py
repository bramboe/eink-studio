"""The child lock: a screen in a child's room, where the button is pressed often and held long.

The frame itself does it (firmware/picpak/main/child_lock.h): holding does nothing, and a short press counts once a
minute. The app only tells it to, and draws a thin border on every image so that everyone can see it. A frame whose
firmware does not know the lock gets no border, because its button still does everything.
"""

from __future__ import annotations

from . import wifi_frames


def shown(device: dict) -> bool:
    """The lock is on, and this frame can do it."""
    return (
        device["settings"].get("child_lock") is True
        and device.get("child_lock") is True
        and wifi_frames.is_wifi_frame(device)
    )


def reported(device: dict, report: dict, over: str) -> bool:
    """Whether the firmware knows the lock. A visit over Bluetooth can leave that out, for lack of room."""
    knows = report.get("child_lock") is True
    return knows or (over == "bluetooth" and device.get("child_lock") is True)
