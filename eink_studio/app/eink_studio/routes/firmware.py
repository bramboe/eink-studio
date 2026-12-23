"""Install E-Ink Studio firmware on a frame that hangs on USB, or put the original back."""

from fastapi import APIRouter, HTTPException

from eink_studio import wifi_frames
from eink_studio.config import Settings
from eink_studio.flasher import Flasher, FlashError


def build_router(settings: Settings, flasher: Flasher | None = None):
    flasher = flasher or Flasher(settings.data_dir)
    router = APIRouter()

    @router.get("/api/firmware")
    def firmware_status() -> dict:
        return flasher.status()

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
