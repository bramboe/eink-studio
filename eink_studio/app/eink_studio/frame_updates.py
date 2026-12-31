"""New firmware for frames that already run ours, over Wi-Fi.

Someone asks for it in the app; the frame hears of it at its next visit and fetches it in parts. The frame itself
checks who signed it and goes back to its old version when the new one does not reach the app. The key to sign with
is not in the app, so somebody who takes over the app still cannot put a program of their own on a frame.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone

from . import wifi_frames
from .flasher import FlashError, bundled_firmware

PART = 28672  # UPDATE_PART in the firmware
FIRST = (0, 1, 13)  # older versions trust a signing key that was lost, and before 0.1.5 there were no updates
MIN_BATTERY = 40
TRIES = 3
QUIET = 180  # seconds; a frame that asks for nothing this long does not go on before its next visit

PROBLEMS = {
    "version": "The frame already has this version or a newer one.",
    "signature": "The frame could not confirm that this firmware is genuine, so it refused it.",
    "battery": f"The battery was below {MIN_BATTERY}%. Charge the frame, then try again.",
    "space": "The firmware does not fit on this frame.",
    "photos": "The memory of the frame is full of photos from its original firmware, so there is no room to keep "
    "that firmware safe. Nothing was changed.",
    "download": "The frame could not fetch all of the firmware. Bring it closer to your Wi-Fi, then try again.",
    "damaged": "The firmware did not arrive in one piece. Try again.",
    "flash": "The frame could not store the firmware. Try again.",
    "wifi": "Firmware only goes over Wi-Fi, and the frame could not reach yours. Bring it closer, then try again.",
    "returned": "The new version could not reach the app, so the frame went back to the version it had.",
}


def numbers(version) -> tuple[int, ...] | None:
    found = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(version or ""))
    return tuple(map(int, found.groups())) if found else None


class Updates:
    def __init__(self, load=bundled_firmware) -> None:
        self._load, self._offer, self._image = load, None, b""
        # Which frames fetch it right now: {id: (when it was asked for, percent, when it last asked for a part)}.
        self._busy: dict[str, tuple[str | None, int, float]] = {}

    def offer(self) -> dict | None:
        """What a frame needs to know about the firmware in the app, or None when it cannot go over Wi-Fi."""
        if self._offer is None:
            self._offer = {}
            try:
                firmware = self._load()
            except (FlashError, OSError, ValueError, KeyError):
                firmware = {}
            if firmware.get("update"):
                self._offer, self._image = firmware["update"], firmware["app"]
        return self._offer or None

    def part(self, number: int) -> bytes:
        return self._image[number * PART : (number + 1) * PART] if self.offer() else b""

    def last_part(self) -> int:
        return (len(self._image) - 1) // PART

    def for_screen(self, device: dict) -> dict | None:
        """What the app shows: {"version", "how": "wifi" | "again", "state", "problem", "progress"}.

        None: nothing newer. "progress" is a percentage from the visit that starts the update, so before the first part.
        """
        offer = self.offer()
        now = numbers((device.get("firmware") or {}).get("version"))
        if not offer or not wifi_frames.is_wifi_frame(device) or not now or now >= numbers(offer["version"]):
            return None
        if now < FIRST:
            return {
                "version": offer["version"],
                "how": "again",
                "state": None,
                "problem": None,
                "progress": None,
            }
        asked = device.get("firmware_update") or {}
        if asked.get("version") != offer["version"]:
            asked = {}
        battery = device.get("battery_percent")
        return {
            "version": offer["version"],
            "how": "wifi",
            "state": asked.get("state"),
            "problem": PROBLEMS.get(asked.get("problem"), PROBLEMS["flash"])
            if asked.get("problem")
            else None,
            "charge_first": battery is not None and battery < MIN_BATTERY,
            "progress": self._progress(device["id"], asked),
        }

    def _progress(self, device_id: str, asked: dict) -> int | None:
        if asked.get("state") not in ("waiting", "installing"):
            return None
        if asked.get("complete"):
            return 100
        asked_at, percent, heard = self._busy.get(device_id, (None, 0, 0.0))
        if asked_at is None or asked_at != asked.get("asked_at") or time.monotonic() - heard > QUIET:
            return None
        return percent

    def _goes_on(self, device: dict, percent: int) -> None:
        asked_at = device["firmware_update"].get("asked_at")
        self._busy[device["id"]] = (asked_at, percent, time.monotonic())

    def starts_now(self, device: dict) -> bool:
        """Whether the frame gets the update at this visit, as far as is known before it reports itself."""
        asked, update = device.get("firmware_update") or {}, self.for_screen(device)
        return bool(
            update
            and update["state"] in ("waiting", "installing")
            and not update["charge_first"]
            and not asked.get("complete")  # it has everything: this is the first visit of the new version
            and asked["tries"] < TRIES
        )

    def ask(self) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        return {"version": self.offer()["version"], "state": "waiting", "asked_at": now, "tries": 0}

    def after_report(self, device: dict, problem) -> tuple[dict | None, dict | None]:
        """What to remember after a frame reported itself, and what to offer it now."""
        asked = device.get("firmware_update")
        update = self.for_screen(device)
        if not asked or not update or update["how"] != "wifi" or not update["state"]:
            return None, None  # done, or nobody asked for this version
        if asked["state"] == "failed":
            return asked, None
        if isinstance(problem, str) and problem:
            return {**asked, "state": "failed", "problem": problem if problem in PROBLEMS else "flash"}, None
        if asked.get("complete"):  # it got everything, and still says it has the old version
            return {**asked, "state": "failed", "problem": "returned"}, None
        if asked["tries"] >= TRIES:
            return {**asked, "state": "failed", "problem": "download"}, None
        if update["charge_first"]:
            self._busy.pop(device["id"], None)
            return asked, None
        self._goes_on(device, 0)
        return asked, self.offer()

    def after_part(self, device: dict, number: int) -> dict | None:
        """What changed by handing out this part."""
        asked = device["firmware_update"]
        self._goes_on(device, 100 * number // (self.last_part() + 1))
        if number == 0:
            return {**asked, "state": "installing", "tries": asked["tries"] + 1}
        return {**asked, "complete": True} if number == self.last_part() else None
