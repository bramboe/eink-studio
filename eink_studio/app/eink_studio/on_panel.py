"""What is on the panel of a frame, as far as the frame has told.

The picture of a screen in the app is what it should show. The frame may still have the one before it, or a screen
of its own, such as *Charging*. At every visit it reports which of the two is on its panel. It draws a new image only
after the visit, so that one counts as sent until the next report. Reading the panel itself is not possible.
"""

from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Settings
from .devices import count_delivery, get_device, get_device_state, update_device
from .panels import panel_for
from .render import RenderResult, unpack
from .render.frame_screens import SCREENS, own_screen
from .render.shades import is_shades, shades_picture, unpack_shades
from .storage import _atomic_bytes

# The one on the panel, the one just sent, and one the frame keeps for after the charger.
KEEP = 3
_ETAG = re.compile(r'"([0-9a-f]{32})"')


def etag_of(frame: bytes) -> str:
    """The name the frame knows an image by."""
    return f'"{hashlib.sha256(frame).hexdigest()[:32]}"'


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _folder(settings: Settings, device_id: str) -> Path:
    return settings.data_dir / "devices" / device_id / "panel"


def _file_name(etag: str) -> str:
    return etag.strip('"')


def _png(image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _keep(settings: Settings, device: dict, etag: str, frame: bytes, turned: bool) -> None:
    """Keep this image as someone in front of the frame sees it. `turned`: made for a frame that hangs upside down."""
    folder = _folder(settings, device["id"])
    path = folder / f"{_file_name(etag)}.png"
    if path.is_file():
        path.touch()
        return
    if is_shades(frame):
        image = shades_picture(unpack_shades(frame))
    else:
        image = RenderResult(unpack(frame), frame, panel_for(device)["palette"]["inks"]).preview_image()
    if turned:
        image = image.rotate(180)
    if device["settings"].get("orientation") == "portrait":
        image = image.rotate(-90, expand=True)
    _atomic_bytes(path, _png(image))
    on_it = (device.get("on_panel") or {}).get("etag") or ""
    for old in sorted(folder.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP:]:
        if old.stem not in on_it:
            old.unlink(missing_ok=True)


def sent(settings: Settings, device_id: str, frame: bytes, turned: bool, after_report: bool) -> None:
    """The frame got this image and draws it after the visit. `after_report`: it has already reported this visit."""
    device, etag = get_device(settings, device_id), etag_of(frame)
    _keep(settings, device, etag, frame, turned)
    coming = {"etag": etag, "at": _now(), "reported": after_report}
    update_device(settings, device_id, {"on_panel": {**(device.get("on_panel") or {}), "next": coming}})


def has(settings: Settings, device_id: str, frame: bytes, turned: bool) -> None:
    """The frame said that this image is on its panel."""
    device, etag = get_device(settings, device_id), etag_of(frame)
    _keep(settings, device, etag, frame, turned)
    update_device(settings, device_id, {"on_panel": {"etag": etag, "at": _now()}})


def by_itself(settings: Settings, device_id: str, turn: dict) -> None:
    """A playlist went on. A frame that has this turn (ahead.py) shows it now, without asking."""
    device = get_device(settings, device_id)
    at = datetime.fromisoformat(turn["last_at"])
    for row in (device.get("ahead") or {}).get("turns") or []:
        if row["item"] != turn["item"] or abs(datetime.fromisoformat(row["at"]) - at) > timedelta(seconds=90):
            continue
        shown = get_device_state(settings, device_id).get("updated_at")
        coming = {"etag": f'"{row["image"]}"', "at": _now(), "reported": True}
        update_device(
            settings,
            device_id,
            {
                "sent_state": shown,
                "sent_photo16": row["photo16"],
                "on_panel": {**(device.get("on_panel") or {}), "next": coming},
            },
        )
        count_delivery(settings, device_id, shown)
        return


def reported(before: dict | None, report: dict) -> dict | None:
    """What to remember after a report. Firmware before 0.1.13 names no screen of its own, so that changes nothing."""
    etag, screen = report.get("etag"), report.get("screen")
    if isinstance(etag, str) and _ETAG.fullmatch(etag):
        seen = {"etag": etag, "at": _now()}
    elif isinstance(screen, str) and screen:
        value, version = report.get("value"), report.get("fw_version")
        seen = {
            "screen": screen if screen in SCREENS else "unknown",
            "value": value[:20] if isinstance(value, str) else "",
            "version": version[:20] if isinstance(version, str) else "",
            "stays": report.get("stays") is True,
            "at": _now(),
        }
    else:
        return before
    coming = (before or {}).get("next")
    # Over Wi-Fi the report follows the image in the same visit, before the frame has drawn it. A later one is about
    # the panel after that, and settles it.
    if coming and not coming["reported"] and coming["etag"] != etag:
        seen["next"] = {**coming, "reported": True}
    return seen


def now(device: dict) -> dict | None:
    """What is on the panel: {"screen": its name or None for an image, "at", "confirmed"}. None: not known."""
    seen = device.get("on_panel") or {}
    coming = seen.get("next")
    if coming and not seen.get("stays"):
        return {"screen": None, "etag": coming["etag"], "at": coming["at"], "confirmed": False}
    if not seen.get("etag") and not seen.get("screen"):
        return None
    return {"screen": seen.get("screen"), "etag": seen.get("etag"), "at": seen["at"], "confirmed": True}


def picture(settings: Settings, device: dict) -> bytes | None:
    """The panel as a PNG, or None when the frame did not tell, or the app no longer has that image."""
    on_it = now(device)
    if on_it is None or on_it["screen"] == "unknown":
        return None
    if on_it["screen"]:
        seen, mac = device["on_panel"], (device.get("wifi") or {}).get("mac") or ""
        name = f"PicPak {mac[-5:].upper()}" if mac else ""
        return _png(own_screen(on_it["screen"], name, seen["value"], seen["version"]).preview_image())
    name = _file_name(on_it["etag"])
    path = _folder(settings, device["id"]) / f"{name}.png"
    given = settings.data_dir / "devices" / device["id"] / "ahead" / f"{name}.bin"
    if not path.is_file() and given.is_file():  # the frame had it before its turn came
        _keep(settings, device, on_it["etag"], given.read_bytes(), device["settings"]["rotate_180"])
    return path.read_bytes() if path.is_file() else None
