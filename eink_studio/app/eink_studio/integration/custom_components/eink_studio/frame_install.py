"""Install E-Ink Studio firmware on a frame over Bluetooth: started by the app, which then asks how far it is.

A web view and not a service, because it takes longer than a service call may and carries over a megabyte.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import re

from homeassistant.components.http import HomeAssistantView
from homeassistant.exceptions import HomeAssistantError

from .nearby import kind_of, nearby
from .protocol import FRAME_BYTES
from .stock import PAIRING_HINT
from .stock_install import SLOT_BYTES, send_firmware

_LOGGER = logging.getLogger(__name__)
SHOWS_UP_WITHIN = 180  # its screen comes first, then it announces itself
AT_ONCE = 2  # an ESP32 proxy keeps three connections; one stays free to read other frames
BUTTON_WITHIN = 30 * 60


class FrameInstallView(HomeAssistantView):
    """POST {address, image, version, screen} starts one, next to others or after them.

    GET returns the last job of every frame: address, state, percent, message."""

    url = "/api/eink_studio/frame_install"
    name = "api:eink_studio:frame_install"

    def __init__(self, hass) -> None:
        self._hass = hass
        self._jobs: dict[str, dict] = {}
        self._room = asyncio.Semaphore(AT_ONCE)

    def _frame(self, address: str, kind: str):
        info = nearby(self._hass).get(address)
        return info if info and kind_of(info) == kind else None

    async def get(self, request):
        if not request["hass_user"].is_admin:
            return self.json({"error": "Only an administrator can install firmware."}, 403)
        jobs = list(self._jobs.values())
        return self.json({"job": jobs[-1] if jobs else None, "jobs": jobs})

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json({"error": "Only an administrator can install firmware."}, 403)
        try:
            payload = await request.json()
            address, version = payload["address"].upper(), payload["version"]
            image = base64.b64decode(payload["image"], validate=True)
            if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address) or len(image) > SLOT_BYTES:
                raise ValueError
            screen = base64.b64decode(payload["screen"], validate=True) if payload.get("screen") else None
            if screen is not None and len(screen) != FRAME_BYTES:
                raise ValueError
            if not re.fullmatch(r"[0-9A-Za-z.]{1,20}", version):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError, binascii.Error):
            return self.json({"error": "Incomplete request."}, 400)
        running = self._jobs.get(address)
        if running and running["state"] not in ("done", "failed"):
            return self.json({"error": "This frame is already being installed."})
        if not self._frame(address, "frame"):
            return self.json({"error": f"The frame is not in reach. {PAIRING_HINT}"})
        self._jobs.pop(address, None)  # the last one started comes last
        job = {"address": address, "percent": 0, "message": None}
        job["state"] = "waiting" if self._room.locked() else "connecting"
        self._jobs[address] = job
        self._hass.async_create_background_task(
            self._work(image, version, screen, job), "eink_studio frame install"
        )
        return self.json({"job": job})

    async def _seen(self, address: str, kind: str, seconds: int) -> bool:
        for _ in range(seconds // 2):
            if self._frame(address, kind):
                return True
            await asyncio.sleep(2)
        return False

    async def _send(self, image: bytes, version: str, screen: bytes | None, job: dict) -> None:
        """Send it when it is its turn. A frame that stopped listening meanwhile does not keep others waiting."""
        while True:
            async with self._room:
                if info := self._frame(job["address"], "frame"):
                    job.update(state="connecting")
                    await send_firmware(info, image, version, lambda **now: job.update(now), screen)
                    return
            job.update(state="button")
            if not await self._seen(job["address"], "frame", BUTTON_WITHIN):
                raise HomeAssistantError(f"The frame is not in reach any more. {PAIRING_HINT}")
            job.update(state="waiting")

    async def _work(self, image: bytes, version: str, screen: bytes | None, job: dict) -> None:
        try:
            await self._send(image, version, screen, job)
            job.update(state="starting")
            if await self._seen(job["address"], "studio", SHOWS_UP_WITHIN):
                job.update(state="done")
                return
            job.update(
                state="failed",
                message="The frame took the firmware, but is not in reach yet. If it shows a six-digit code, "
                "it worked: press its button and go back to the list.",
            )
        except HomeAssistantError as err:
            job.update(state="failed", message=str(err))
        except Exception:
            _LOGGER.exception("Installing firmware stopped")
            job.update(state="failed", message="Something went wrong. See the Home Assistant log.")
        finally:
            if job["state"] not in ("done", "failed"):
                job.update(state="failed", message="The installation was stopped.")
