"""A new frame can be added with the button of a frame that is in the app already.

A new frame that is on the Wi-Fi but not added yet calls in again and again (wifi_frames.Waiting). In the first minutes
of that, a single press on a frame in the app shows a question on that frame, and one more press means yes. Anything
else brings its own image back. docs/Decisions.md, item 86, says why it works like this.

A press answers what is on the panel. Every visit names the image the frame shows, so a question that never got there,
because its download failed, cannot be answered by someone who presses once more because nothing happened.

In memory only: after a restart of the app the new frame calls again by itself, and the next press asks again.
"""

from __future__ import annotations

import time

from . import panel_marks, wifi_frames
from .config import Settings
from .devices import image_path
from .on_panel import etag_of
from .panels import panel_for, render_for
from .render.add_frame import add_frame_image
from .start_screen import app_address

STAYS_FOR = 120  # seconds, until the frame comes back for its own image
ANSWER_WITHIN = 180  # from the press: also the time to draw the question, and to come back
# These do something in the home. Whoever presses for the light should not get a question instead.
AT_HOME = {"send_to_ha", "run_script"}


def name_on_screen(mac: str) -> str:
    """What the new frame calls itself on its own screen (screen_frame_name in the firmware)."""
    return f"PicPak {mac[-5:]}"


def may_ask(settings: Settings, device: dict) -> bool:
    """Whether this frame asks at all. Not with a child lock on: children press again and again. And not without an
    image of its own to bring back, because the question would stay on the panel."""
    return (
        wifi_frames.is_wifi_frame(device)
        and not device.get("removing")
        and not device["settings"].get("child_lock")
        and device["settings"]["button"]["single"]["action"] not in AT_HOME
        and (
            image_path(settings, device["id"], "frame.bin").is_file()
            or app_address(settings) is not None  # then an empty screen shows the code that leads to it
        )
    )


class Questions:
    def __init__(self, settings: Settings, waiting: wifi_frames.Waiting) -> None:
        self._settings, self._waiting = settings, waiting
        self._open: dict[str, dict] = {}  # screen -> the question it shows, or gets at this visit
        self._asked: dict[tuple[str, str], float] = {}  # (screen, new frame) -> when that one was new

    def shown(self, device_id: str) -> bytes | None:
        """The question this frame should show now, turned the way it hangs."""
        question = self._open.get(device_id)
        return question and question["frame"]

    def over(self, device_id: str, panel: str | None) -> dict | None:
        """The frame is back. Gives the question when that is what its panel shows."""
        question = self._open.pop(device_id, None)
        if question is None or panel != question["etag"]:
            return None
        # Each frame asks once for a new one, so whoever ignores it has the button back.
        self._asked[device_id, question["mac"]] = question["since"]
        return question

    def pressed(
        self, device: dict, press: str, panel: str | None, ask: bool = True
    ) -> tuple[str, str] | None:
        """What this press is about: ("ask_to_add" | "add_frame" | "not_added", the address of the new frame). None:
        nothing new, so the button does its own work."""
        before = self.over(device["id"], panel)
        if before:
            in_time = time.monotonic() - before["at"] <= ANSWER_WITHIN
            yes = press == "single" and in_time and self._is_waiting(before["mac"])
            return "add_frame" if yes else "not_added", before["mac"]
        found = self._to_ask(device) if ask and press == "single" and may_ask(self._settings, device) else []
        if not found:
            return None
        (mac, since), more = found[0], len(found) > 1
        self._open[device["id"]] = self._question(device, mac, since, more)
        return "ask_to_add", mac

    def _is_waiting(self, mac: str) -> bool:
        return self._waiting.get(mac) is not None and not wifi_frames.is_linked(self._settings, mac)

    def _to_ask(self, device: dict) -> list[tuple[str, float]]:
        self._asked = {key: since for key, since in self._asked.items() if self._waiting.get(key[1])}
        return [
            (mac, since)
            for mac, since in self._waiting.new()
            if self._asked.get((device["id"], mac)) != since and self._is_waiting(mac)
        ]

    def _question(self, device: dict, mac: str, since: float, more: bool) -> dict:
        portrait = device["settings"].get("orientation") == "portrait"
        twice = device.get("double_press") is True
        twice = twice and device["settings"]["button"]["double"]["action"] != "none"
        image = add_frame_image(
            name_on_screen(mac), round(STAYS_FOR / 60), twice=twice, more=more, portrait=portrait
        )
        drawn = render_for(panel_for(device), image, photo=False, portrait=portrait).frame
        frame = panel_marks.turned(device, drawn)
        return {"mac": mac, "since": since, "at": time.monotonic(), "frame": frame, "etag": etag_of(frame)}
