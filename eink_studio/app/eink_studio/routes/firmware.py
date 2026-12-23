"""Install E-Ink Studio firmware on a frame, over Bluetooth or USB, or put a USB backup back."""

import base64

from fastapi import APIRouter, HTTPException

from eink_studio import ha_client, wifi_frames
from eink_studio.config import Settings
from eink_studio.devices import frame_name
from eink_studio.flasher import APP, Flasher, FlashError, bundled_firmware
from eink_studio.render import render_flat
from eink_studio.render.installing import installing_image


def build_router(settings: Settings, flasher: Flasher | None = None):
    flasher = flasher or Flasher(settings.data_dir)
    router = APIRouter()

    @router.get("/api/firmware")
    def firmware_status() -> dict:
        status = flasher.status()
        return {**status, "backups": [named(b) for b in status["backups"]], "job": named(status["job"])}

    def named(row: dict | None) -> dict | None:
        return {**row, "name": frame_name(settings, row["address"])} if row else row

    async def ask_home_assistant(call) -> dict:
        try:
            answer = await call
        except HTTPException as error:
            if error.status_code == 404:
                raise HTTPException(502, "Restart Home Assistant once to load the new integration") from error
            raise
        if not isinstance(answer, dict):
            raise HTTPException(502, "Home Assistant gave no answer")
        if answer.get("error"):
            raise HTTPException(409, answer["error"])
        if "jobs" in answer:
            answer = {**answer, "jobs": [named(job) for job in answer["jobs"]]}
        return {**answer, "job": named(answer.get("job"))}

    @router.get("/api/firmware/bluetooth")
    async def bluetooth_status() -> dict:
        """The Bluetooth installation Home Assistant is doing or did last: {"job": … or null}."""
        return await ask_home_assistant(ha_client._ha_api_get(settings, "eink_studio/frame_install"))

    @router.post("/api/firmware/{address}/bluetooth", status_code=202)
    async def install_over_bluetooth(address: str) -> dict:
        """Next to the original program, which stays on the frame."""
        mac = wifi_frames.valid_mac(address)
        if mac is None:
            raise HTTPException(422, "Choose a frame")
        try:
            firmware = bundled_firmware()
        except FlashError as error:
            raise HTTPException(409, str(error)) from error
        payload = {
            "address": mac,
            "version": firmware["version"],
            "screen": base64.b64encode(render_flat(installing_image().tobytes()).frame).decode(),
            "image": base64.b64encode(firmware["parts"][APP]).decode(),
        }
        return await ask_home_assistant(
            ha_client._ha_api_post(settings, "eink_studio/frame_install", payload, timeout=60)
        )

    @router.post("/api/firmware/{address}/{action}", status_code=202)
    def work_on_frame(address: str, action: str) -> dict:
        mac = wifi_frames.valid_mac(address)
        if mac is None or action not in ("install", "restore"):
            raise HTTPException(422, "Choose a frame")
        try:
            return flasher.start(mac, action)
        except FlashError as error:
            raise HTTPException(409, str(error)) from error

    return router
