"""Photos in 16 shades, for the screens whose frame can draw them (render/shades.py makes them).

Such a screen has a second image beside its four-ink one. It takes seconds to make, so that happens in the background.
The four-ink image stays the one for everything else: a frame that cannot do it now, a visit over Bluetooth, a photo
split over screens, and as long as the second image is not there.
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Lock

from .config import Settings
from .panels import DEFAULT_PANEL, design_shades, panel_for, screen_photo
from .render import shades
from .storage import _atomic_bytes, _read_json, write_json

_LOGGER = logging.getLogger(__name__)
IMAGE, PREVIEW, NOTE = "photo16.bin", "photo16.png", "photo16.json"

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photo16")  # one at a time: it is heavy work
_jobs: dict[tuple, Future] = {}
_guard = Lock()


def chosen(device: dict) -> bool:
    """The screen is set to it, and its frame says that it can."""
    return (
        device["settings"].get("photo16") is True
        and device.get("photo16") is True
        and not device.get("photo16_stopped")
        and panel_for(device)["id"] == DEFAULT_PANEL
    )


def _folder(settings: Settings, device: dict) -> Path:
    return settings.data_dir / "devices" / device["id"]


def _shown(folder: Path) -> tuple[str, str] | None:
    """The photo on this screen and the moment it was put there; None for anything else."""
    state = _read_json(folder / "state.json", None) or {}
    item, moment = state.get("current_item") or {}, state.get("updated_at")
    if state.get("slice") or item.get("type") != "photo" or not item.get("id") or not moment:
        return None
    return item["id"], moment


def _is_made(settings: Settings, device: dict) -> bool:
    folder = _folder(settings, device)
    shown = _shown(folder) if chosen(device) else None
    note = _read_json(folder / NOTE, None) or {}
    return shown is not None and note.get("for") == shown[1] and note.get("version") == shades.VERSION


def ready(settings: Settings, device: dict) -> bytes | None:
    """What this screen shows now, in 16 shades, if that is made."""
    if not _is_made(settings, device):
        return None
    try:
        data = (_folder(settings, device) / IMAGE).read_bytes()
    except OSError:
        return None
    return data if shades.is_shades(data) else None


def on_preview(settings: Settings, device: dict) -> bool:
    """Whether the frame has the 16 shades, or gets them at its next visit."""
    if not _is_made(settings, device):
        return False
    has_it = device.get("sent_state") == _shown(_folder(settings, device))[1]
    return device.get("sent_photo16") is True if has_it else True


def preview_path(settings: Settings, device: dict) -> Path | None:
    path = _folder(settings, device) / PREVIEW
    return path if on_preview(settings, device) and path.is_file() else None


def _make(settings: Settings, device: dict, item_id: str, moment: str) -> None:
    folder, root = _folder(settings, device), settings.data_dir / "designs" / item_id
    try:
        design = _read_json(root / "design.json", None)
        if not isinstance(design, dict):
            return
        own = screen_photo(root, design, device["id"])
        # As in display_item: the framing in the editor belongs to the item's shared photo.
        design = {**design, "crop": {}} if own else design
        made = design_shades(own or root, design, device["settings"].get("orientation", "landscape"))
        if made is None or _shown(folder) != (item_id, moment):
            return  # not a photo of ours, or the screen shows something else by now
        _atomic_bytes(folder / IMAGE, made.frame)
        _atomic_bytes(folder / PREVIEW, made.preview)
        write_json(folder / NOTE, {"for": moment, "version": shades.VERSION})
    except Exception:  # noqa: BLE001 - the four-ink image is there
        _LOGGER.exception("Could not make the photo on %s in 16 shades", device.get("name"))


def in_background(work, *args) -> None:
    """Do this after the photos that are being made, not beside them."""
    _worker.submit(work, *args)


def prepare(settings: Settings, device: dict) -> Future | None:
    """Start making the image of what this screen shows now. None when there is nothing to make."""
    if not chosen(device) or _is_made(settings, device):
        return None
    shown = _shown(_folder(settings, device))
    if shown is None or not shades.available():
        return None
    key = (str(settings.data_dir), device["id"], shown[1])
    with _guard:
        for old in [k for k, job in _jobs.items() if job.done()]:
            del _jobs[old]
        if key not in _jobs:
            _jobs[key] = _worker.submit(_make, settings, device, *shown)
        return _jobs[key]


async def wait_for(settings: Settings, device: dict, seconds: float) -> bytes | None:
    """`ready`, with some patience for an image that is being made right now."""
    job = await asyncio.to_thread(prepare, settings, device)
    if job is not None:
        await asyncio.wait({asyncio.wrap_future(job)}, timeout=seconds)
    return ready(settings, device)


def forget(settings: Settings, device: dict) -> None:
    for name in (NOTE, IMAGE, PREVIEW):
        (_folder(settings, device) / name).unlink(missing_ok=True)
