"""The next turns of a playlist, for a frame that shows them by itself.

A frame has room for about a hundred images. At a visit over Wi-Fi the app gives it a list of what comes next and when;
the frame fetches the images it does not have and shows each at its time, with the radio off. So a playlist goes on
when the Wi-Fi or the app is away, and the frame needs fewer visits. The list ends where the app cannot know what comes:
at an item with live content, a rule with a time, or after TURNS turns. firmware/picpak/main/plan_core.h has the same
layout and numbers.

`devices/<id>/ahead/` holds the images, `index.json` which picture each was made from, and `plan.json` the last list.
What the frame says it has of that list is in the screen itself, under `ahead`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import struct
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import groups, panel_marks, photo16, scheduler
from .config import Settings
from .devices import get_device
from .panels import design_render, design_shades, design_slices, panel_for, screen_photo
from .render import FRAME_BYTES, shades
from .storage import _atomic_bytes, _read_json, file_lock, write_json
from .wifi_frames import later

_LOGGER = logging.getLogger(__name__)
TURNS = 48  # PLAN_TURNS in the firmware
KEEP = 120  # images per screen: a little more than the frame itself has room for
SAME = timedelta(seconds=90)  # two moments this close are the same turn
IMAGE = re.compile(r"[0-9a-f]{32}")
_TOLD = re.compile(r"([0-9a-f]{8}):(\d{1,2})")


def folder(settings: Settings, device_id: str) -> Path:
    return settings.data_dir / "devices" / device_id / "ahead"


def _source(settings: Settings, device: dict, design: dict, in_shades: bool) -> str:
    """Changes whenever the image of this item on this screen would."""
    root, rows = settings.data_dir / "designs" / design["id"], []
    for name in ("design.json", "frame.bin", "original.png"):
        try:
            found = (root / name).stat()
            rows.append((found.st_mtime_ns, found.st_size))
        except OSError:
            rows.append(None)
    wanted = device["settings"]
    look = [wanted.get("orientation", "landscape"), wanted["rotate_180"], shades.VERSION if in_shades else 0]
    look += [*panel_marks.marks(device), groups.share(device.get("assignment"), design)]
    return hashlib.sha256(json.dumps([design["id"], rows, look]).encode()).hexdigest()[:32]


def _draw(settings: Settings, device: dict, design: dict, in_shades: bool) -> bytes | None:
    """The image as display_item and the frame server would make it, to the byte: the frame knows it by that."""
    image = _plain(settings, device, design, in_shades)
    return panel_marks.turned(device, panel_marks.marked(device, image)) if image else None


def _plain(settings: Settings, device: dict, design: dict, in_shades: bool) -> bytes | None:
    root = settings.data_dir / "designs" / design["id"]
    orientation = device["settings"].get("orientation", "landscape")
    part = groups.share(device.get("assignment"), design)
    if part:  # never in 16 shades, as on the screen itself
        index, count, gap = part["index"], part["count"], part.get("gap_mm", 0)
        drawn = design_slices(root, design, panel_for(device), count, orientation, only=index, gap_mm=gap)
        return drawn[0].frame if len(drawn[0].frame) == FRAME_BYTES else None
    if screen_photo(root, design, device["id"]) or not (root / "frame.bin").is_file():
        return None
    made = design_shades(root, design, orientation) if in_shades else None
    if made is not None:
        return made.frame
    frame = design_render(root, design, panel_for(device), orientation).frame
    return frame if len(frame) == FRAME_BYTES else None


def _try_to_draw(settings: Settings, device: dict, design: dict, in_shades: bool) -> bytes | None:
    try:
        return _draw(settings, device, design, in_shades)
    except Exception:  # noqa: BLE001 - the list ends here, and the frame visits for this one
        _LOGGER.exception("Could not make %s in advance", design.get("name"))
        return None


def _name(rows: list, repeat: int) -> str:
    return hashlib.sha256(json.dumps([rows, repeat]).encode()).hexdigest()[:8]


def make(settings: Settings, device_id: str, now: datetime, able: bool, patience: float = 1e9) -> dict | None:
    """The list for this screen, and its images. None: nothing to show by itself.

    `able`: the frame can draw 16 shades now. After `patience` seconds of drawing the list ends early; the rest is
    drawn in the background, for the next visit."""
    device, until = get_device(settings, device_id), time.monotonic() + patience
    rows, then, repeat = scheduler.coming_turns(settings, device_id, now, TURNS)
    home = folder(settings, device_id)
    in_shades = able and photo16.chosen(device) and shades.available()
    turns: list[dict] = []
    with file_lock(home / "index.json"):
        index = _read_json(home / "index.json", None)
        index = index if isinstance(index, dict) else {}
        before = dict(index)
        for moment, design in rows:
            source = _source(settings, device, design, in_shades)
            image = index.pop(source, None)
            if not image or not (home / f"{image}.bin").is_file():
                if time.monotonic() > until:
                    photo16.in_background(_quietly, settings, device_id, now, able)
                    image = None
                else:
                    data = _try_to_draw(settings, device, design, in_shades)
                    image = data and hashlib.sha256(data).hexdigest()[:32]
                    if data:
                        _atomic_bytes(home / f"{image}.bin", data)
            if not image:
                then, repeat = moment, 0
                break
            index[source] = image  # the last used goes last
            turns.append({"at": moment.isoformat(), "item": design["id"], "image": image})
        index = dict(list(index.items())[-KEEP:])
        if index != before:
            for path in home.glob("*.bin"):
                if path.stem not in index.values():
                    path.unlink(missing_ok=True)
            write_json(home / "index.json", index)
        if not turns:
            (home / "plan.json").unlink(missing_ok=True)
            return None
        for turn in turns:
            turn["photo16"] = (home / f"{turn['image']}.bin").stat().st_size != FRAME_BYTES
        plan = {
            "name": _name([[t["at"], t["image"]] for t in turns], repeat),
            "turns": turns,
            "then": then.isoformat() if then else None,
            "repeat_s": repeat,
        }
        if _read_json(home / "plan.json", None) != plan:
            write_json(home / "plan.json", plan)
    return plan


def _quietly(settings: Settings, device_id: str, now: datetime, able: bool) -> None:
    try:
        make(settings, device_id, now, able)
    except Exception:  # noqa: BLE001 - the frame visits as before
        _LOGGER.exception("Could not make the images that come next for %s", device_id)


def packed(settings: Settings, device_id: str, now: datetime) -> bytes | None:
    """The last list as the frame reads it."""
    plan = _read_json(folder(settings, device_id) / "plan.json", None)
    if not plan:
        return None
    out = struct.pack(">BBHI", 1, len(plan["turns"]), 0, plan["repeat_s"])
    for turn in plan["turns"]:
        wait = max(0.0, (datetime.fromisoformat(turn["at"]) - now).total_seconds())
        # A little late, so the app is never behind the frame. Days ahead that no longer matters: it visits before.
        wait = min(later(wait), int(wait) + 120)
        out += struct.pack(">I16sB", wait, bytes.fromhex(turn["image"]), turn["photo16"])
    return out


def image(settings: Settings, device_id: str, name: str) -> bytes | None:
    path = folder(settings, device_id) / f"{name}.bin"
    return path.read_bytes() if IMAGE.fullmatch(name) and path.is_file() else None


def _part(plan: dict, count: int) -> dict:
    """The first turns of a list, for a frame that does not have all images yet."""
    turns = plan["turns"]
    until = turns[count]["at"] if count < len(turns) else plan["then"]
    return {"name": plan["name"], "turns": turns[:count], "until": until}


def reported(settings: Settings, device: dict, report: dict) -> dict | None:
    """What the frame has of a list, to remember with the screen. None: nothing, or of a list nobody knows any more."""
    told = _TOLD.fullmatch(report["ahead"]) if isinstance(report.get("ahead"), str) else None
    if not told or not int(told[2]):
        return None
    plan = _read_json(folder(settings, device["id"]) / "plan.json", None)
    if plan and plan["name"] == told[1]:
        return _part(plan, int(told[2]))
    before = device.get("ahead")
    return before if before and before["name"] == told[1] else None


def goes_on(before: dict | None, plan: dict | None, now: datetime) -> bool:
    """Is what the frame has still what comes next? For a visit over Bluetooth, which cannot bring a new list."""
    if not before or not plan:
        return False
    left = [t for t in before["turns"] if datetime.fromisoformat(t["at"]) > now]
    return bool(left) and all(
        mine["image"] == new["image"]
        and abs(datetime.fromisoformat(mine["at"]) - datetime.fromisoformat(new["at"])) < SAME
        for mine, new in zip(left, plan["turns"], strict=False)
    )
