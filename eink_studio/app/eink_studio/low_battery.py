"""The battery icon: from 20% down, a small red battery on the image of a frame, so you see it without the app.

E-ink keeps its image without power, so the icon is still there when the battery is empty. It goes again above 30% or on
a charger. The gap between the two keeps it from coming and going, because every change costs a refresh of the panel.
"""

from __future__ import annotations

from . import wifi_frames

ON_AT, OFF_ABOVE = 20, 30


def after(before: bool, percent: int, charging: bool | None) -> bool:
    """Whether the icon belongs on the image after this report."""
    if charging or percent > OFF_ABOVE:
        return False
    return percent <= ON_AT or before


def shown(device: dict) -> bool:
    """Only on frames with our own firmware: they tell the battery at every visit and fetch their image."""
    return device.get("battery_low") is True and wifi_frames.is_wifi_frame(device)
