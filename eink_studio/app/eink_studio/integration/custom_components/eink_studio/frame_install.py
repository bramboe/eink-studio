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


class FrameInstallView(HomeAssistantView):
    """POST {address, image, version, screen} starts it. GET returns the last job: address, state, percent, message."""

    url = "/api/eink_studio/frame_install"
    name = "api:eink_studio:frame_install"

    def __init__(self, hass) -> None:
        self._hass = hass
        self._job: dict | None = None

    async def get(self, request):
        if not request["hass_user"].is_admin:
            return self.json({"error": "Only an administrator can install firmware."}, 403)
        return self.json({"job": self._job})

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
        if self._job and self._job["state"] not in ("done", "failed"):
            return self.json({"error": "Another frame is being installed. Wait until it is ready."})
        info = nearby(self._hass).get(address)
        if info is None or kind_of(info) != "frame":
            return self.json({"error": f"The frame is not in reach. {PAIRING_HINT}"})
        self._job = {"address": address, "state": "connecting", "percent": 0, "message": None}
        self._hass.async_create_background_task(
            self._work(info, image, version, screen, self._job), "eink_studio frame install"
        )
        return self.json({"job": self._job})

    async def _work(self, info, image: bytes, version: str, screen: bytes | None, job: dict) -> None:
        try:
            await send_firmware(info, image, version, lambda **now: job.update(now), screen)
            job.update(state="starting")
            for _ in range(SHOWS_UP_WITHIN // 2):
                seen = nearby(self._hass).get(job["address"])
                if seen and kind_of(seen) == "studio":
                    job.update(state="done")
                    return
                await asyncio.sleep(2)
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
