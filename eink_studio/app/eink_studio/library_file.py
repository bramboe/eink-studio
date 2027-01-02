"""The library as one file, to keep or to take to another E-Ink Studio: items, playlists and rules.

Not in it: screens, keys, connected sources and the bin. A photo is packed as a JPEG of high quality. What comes in is
checked and drawn again here, as if someone made it in the app: nothing in the file is trusted, and nothing that is
already in the library changes. Rules come in switched off and without screens, playlists without screens.
"""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException
from PIL import Image

from . import __version__
from .config import Settings
from .designs_store import (
    MAX_UPLOAD,
    _parse_source_refresh,
    _parse_values,
    _save_drawing_canvas,
    _store_design,
    photo_pair,
)
from .ics import load_url as load_ics_url
from .panels import combo_ids, draw_template
from .render import COLOUR_STYLES, render_flat, render_rgb
from .render.templates import TEMPLATE_SPECS
from .schedule import list_playlists, list_rules, save_playlist, save_rule
from .storage import _read_json

_LOGGER = logging.getLogger(__name__)
FORMAT, VERSION = "eink-studio-library", 1
MANIFEST = "manifest.json"
PART = 8 * 1024 * 1024  # one upload carries at most this; Home Assistant refuses much larger ones
MAX_FILE = 1024 * 1024 * 1024
MAX_ITEMS = 2000
MAX_PIXELS = 40_000_000
NOT_OURS = "This is not a library file of E-Ink Studio"

_PICTURE = re.compile(r"items/[0-9a-f]{32}/(?:original\.jpg|full\.png|drawing\.png)")
_SPECS = {spec["id"]: spec for spec in TEMPLATE_SPECS}
_KEPT = ("id", "name", "template", "config", "adjust", "crop", "mat", "colour_style", "source_refresh")


# ---------- out ----------
_EXPORT = "library-export-"


def export_folder(settings: Settings) -> Path:
    """A place for the zip until it is sent. One of a download that broke off goes now."""
    for old in settings.data_dir.glob(f"{_EXPORT}*"):
        if time.time() - old.stat().st_mtime > 3600:
            shutil.rmtree(old, ignore_errors=True)
    return Path(tempfile.mkdtemp(dir=settings.data_dir, prefix=_EXPORT))


def write(settings: Settings, target: Path) -> None:
    """Put the library in a zip at `target`."""
    items = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as out:
        for folder in sorted((settings.data_dir / "designs").glob("*/")):
            item = _read_json(folder / "design.json", None)
            if not isinstance(item, dict) or item.get("id") != folder.name:
                continue
            # An album is a link that opens it, so that stays here: the photo of now goes along.
            row = {key: item[key] for key in _KEPT if item.get(key) is not None}
            row["template"] = item.get("template") or "photo"
            row["config"] = item.get("config") or item.get("template_values") or {}
            row["updated_at"] = str(item.get("updated_at") or "")
            for name, data in _pictures(folder, row["template"]):
                out.writestr(f"items/{folder.name}/{name}", data)
            items.append(row)
        manifest = {
            "format": FORMAT,
            "version": VERSION,
            "app": __version__,
            "made_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "items": items,
            "playlists": list_playlists(settings),
            "rules": list_rules(settings),
        }
        text = json.dumps(manifest, ensure_ascii=False, indent=1).encode()
        out.writestr(MANIFEST, text, zipfile.ZIP_DEFLATED)


def _pictures(folder: Path, template: str):
    if template == "drawing":
        for name in ("full.png", "drawing.png"):
            source = folder / name
            if not source.is_file() and name == "full.png":
                source = folder / "source.png"  # from before drawings were kept at full size
            if source.is_file():
                yield name, source.read_bytes()
    elif _SPECS.get(template, {}).get("type") == "photo":
        source = next((folder / n for n in ("original.png", "source.png") if (folder / n).is_file()), None)
        if source:
            out = io.BytesIO()
            Image.open(source).convert("RGB").save(out, "JPEG", quality=95, subsampling=0)
            yield "original.jpg", out.getvalue()


# ---------- in ----------
class NotALibrary(ValueError):
    """This file cannot be used, with a reason for the user."""


def read(path: Path) -> tuple[zipfile.ZipFile, dict]:
    """Open a library file and check its shape. The caller closes it."""
    try:
        pack = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as err:
        raise NotALibrary(NOT_OURS) from err
    try:
        names = pack.namelist()
        if len(names) > 3 * MAX_ITEMS or names.count(MANIFEST) != 1:
            raise NotALibrary(NOT_OURS)
        try:
            manifest = json.loads(_unpacked(pack, MANIFEST))
        except (ValueError, RecursionError) as err:
            raise NotALibrary(NOT_OURS) from err
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise NotALibrary(NOT_OURS)
        if manifest.get("version") != VERSION:
            raise NotALibrary("This file was made by a newer E-Ink Studio. Update this one first")
        for key in ("items", "playlists", "rules"):
            rows = manifest.get(key)
            if not isinstance(rows, list) or len(rows) > MAX_ITEMS:
                raise NotALibrary(NOT_OURS)
            manifest[key] = [row for row in rows if isinstance(row, dict)]
        return pack, manifest
    except BaseException:
        pack.close()
        raise


def _unpacked(pack: zipfile.ZipFile, name: str) -> bytes:
    """One file from the zip. What it says about its own size does not count."""
    try:
        with pack.open(name) as stream:
            data = stream.read(MAX_UPLOAD + 1)
    except (KeyError, zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as err:
        raise NotALibrary("A picture is missing or damaged") from err
    if len(data) > MAX_UPLOAD:
        raise NotALibrary("A picture is too large")
    return data


def _picture(pack: zipfile.ZipFile, item_id, name: str) -> bytes:
    path = f"items/{item_id}/{name}"
    if not _PICTURE.fullmatch(path):
        raise NotALibrary("A picture is missing or damaged")
    data = _unpacked(pack, path)
    try:
        width, height = Image.open(io.BytesIO(data)).size
    except Exception as err:  # noqa: BLE001 - whatever Pillow makes of a damaged file
        raise NotALibrary("A picture is missing or damaged") from err
    if width * height > MAX_PIXELS:
        raise NotALibrary("A picture is too large")
    return data


def _source(settings: Settings, item: dict) -> tuple[dict | None, bool]:
    """Where the item gets its content, and whether that had to be left out: it is not connected here."""
    wanted = item.get("source_refresh")
    if not isinstance(wanted, dict) or not wanted.get("enabled"):
        return None, False
    try:
        found = _parse_source_refresh(json.dumps(wanted), item["template"])
    except HTTPException:
        return None, True
    entities = found.get("rooms") or any(
        found.get(f"{kind}_entity") for kind in ("weather", "calendar", "sensor", "todo")
    )
    if (entities and not settings.supervisor_token) or (found["ics"] and not load_ics_url(settings.data_dir)):
        return None, True
    return found, False


def _add(settings: Settings, pack: zipfile.ZipFile, item: dict, ids: dict, change) -> bool:
    """Make one item. Returns whether it lost its source."""
    name, template = item.get("name"), item.get("template")
    if (
        not isinstance(name, str)
        or not name.strip()
        or not isinstance(template, str)
        or template not in _SPECS
    ):
        raise NotALibrary("This kind of item is not known here")
    values = _parse_values(json.dumps(item.get("config") or {}))
    if template == "combo":
        values.update(
            zip(("first", "second"), (ids.get(part, "") for part in combo_ids(values)), strict=True)
        )
    kind, original, layer = _SPECS[template].get("type", "photo"), None, None
    if template == "drawing":
        full = _picture(pack, item.get("id"), "full.png")
        original = photo_pair(full)[1]
        path = f"items/{item['id']}/drawing.png"
        layer = _picture(pack, item["id"], "drawing.png") if path in pack.namelist() else full
    elif kind == "photo":
        original = photo_pair(_picture(pack, item.get("id"), "original.jpg"))[1]
    refresh, lost = _source(settings, item)
    image = draw_template(settings.data_dir / "designs", template, values, original)
    made = _store_design(
        settings,
        " ".join(name.split())[:80],
        (render_rgb if kind == "photo" else render_flat)(image.tobytes()),
        template_id=template,
        template_values=values,
        source_refresh=refresh,
        source_image=image,
        original_image=original if kind == "photo" else None,
        design_type=kind,
    )
    folder = settings.data_dir / "designs" / made["id"]
    if template == "drawing":
        original.save(folder / "full.png", format="PNG", optimize=True)
        _save_drawing_canvas(folder, layer)
    if isinstance(item.get("id"), str):
        ids[item["id"]] = made["id"]
    look = {"colour_style": item["colour_style"]} if item.get("colour_style") in COLOUR_STYLES else {}
    if kind == "photo":
        look |= {key: item[key] for key in ("adjust", "crop", "mat") if isinstance(item.get(key), dict)}
    if look:
        try:
            change(folder, made["id"], look)
        except HTTPException as err:  # it is there, only as a new item would look
            _LOGGER.warning("The look of %s could not be taken over: %s", made["id"], err.detail)
    return lost


def _in_order(items: list[dict]) -> list[dict]:
    """The oldest first, so the library keeps its order, and combinations after what they are made of."""
    return sorted(items, key=lambda row: (row.get("template") == "combo", str(row.get("updated_at") or "")))


def bring_in(
    settings: Settings, pack: zipfile.ZipFile, manifest: dict, change, tell=lambda done: None
) -> dict:
    """Add everything in the file. `change(folder, id, payload)` changes an item as the editor does."""
    ids: dict[str, str] = {}
    result = {"items": 0, "playlists": 0, "rules": 0, "without_source": 0, "skipped": []}

    def skip(row: dict, err: Exception) -> None:
        name = row.get("name")
        known = isinstance(err, (HTTPException, NotALibrary, ValueError))
        reason = (getattr(err, "detail", None) or str(err)) if known else "It could not be read"
        result["skipped"].append(
            {"name": name[:80] if isinstance(name, str) else "?", "reason": str(reason)[:200]}
        )

    for count, item in enumerate(_in_order(manifest["items"]), 1):
        try:
            result["without_source"] += _add(settings, pack, item, ids, change)
            result["items"] += 1
        except Exception as err:  # noqa: BLE001 - one bad item must not stop the others
            _LOGGER.warning("An item of the library file was left out: %s", err)
            skip(item, err)
        tell(count)
    for row in manifest["playlists"]:
        try:
            there = [i for i in row.get("design_ids") or [] if isinstance(i, str) and i in ids]
            own = row.get("item_settings") if isinstance(row.get("item_settings"), dict) else {}
            save_playlist(
                settings,
                {
                    **{key: row.get(key) for key in ("name", "quiet_start", "quiet_end")},
                    "interval_seconds": row.get("interval_seconds", 3600),
                    "order": row.get("order", "listed"),
                    "design_ids": [ids[i] for i in there],
                    "item_settings": {ids[i]: own[i] for i in there if i in own},
                    "target_device_ids": [],
                    "enabled": row.get("enabled") is not False,
                },
            )
            result["playlists"] += 1
        except Exception as err:  # noqa: BLE001
            skip(row, err)
    for row in manifest["rules"]:
        try:
            save_rule(
                settings,
                {
                    **{key: row.get(key) for key in ("name", "trigger", "quiet_start", "quiet_end")},
                    "duration": row.get("duration", 600),
                    "design_id": ids.get(row.get("design_id")),
                    "target_device_ids": [],
                    "enabled": False,
                },
            )
            result["rules"] += 1
        except Exception as err:  # noqa: BLE001
            skip(row, err)
    return result


# ---------- the upload in parts, and the work behind it ----------
class Import:
    """One file at a time. Drawing a large library takes minutes, longer than a browser or proxy waits."""

    def __init__(self, settings: Settings) -> None:
        self._settings, self._lock = settings, threading.Lock()
        self._path = settings.data_dir / "library-import.zip"
        self._path.unlink(missing_ok=True)  # the app stopped halfway
        self.now = {"state": "idle"}

    def take(self, offset: int, data: bytes) -> int:
        """The next part of the file. The first one starts anew."""
        with self._lock:
            if self.now["state"] == "working":
                raise HTTPException(409, "A library file is being added already")
            if offset == 0:
                self._path.write_bytes(b"")
                self.now = {"state": "receiving"}
            have = self._path.stat().st_size if self._path.is_file() else -1
            if self.now["state"] != "receiving" or have != offset:
                raise HTTPException(409, "The upload was interrupted. Choose the file again")
            if have + len(data) > MAX_FILE:
                self._path.unlink()
                raise HTTPException(413, "This file is larger than 1 GB")
            with self._path.open("ab") as out:
                out.write(data)
            return have + len(data)

    def start(self, change) -> dict:
        with self._lock:
            if self.now["state"] != "receiving":
                raise HTTPException(409, "Choose the file again")
            try:
                pack, manifest = read(self._path)
            except NotALibrary as err:
                self._path.unlink(missing_ok=True)
                self.now = {"state": "idle"}
                raise HTTPException(422, str(err)) from err
            self.now = {"state": "working", "done": 0, "total": len(manifest["items"])}
        threading.Thread(target=self._work, args=(pack, manifest, change), daemon=True).start()
        return self.now

    def _work(self, pack: zipfile.ZipFile, manifest: dict, change) -> None:
        total = len(manifest["items"])

        def tell(done: int) -> None:
            self.now = {"state": "working", "done": done, "total": total}

        try:
            with pack:
                end = {"state": "done", **bring_in(self._settings, pack, manifest, change, tell)}
        except Exception:  # noqa: BLE001
            _LOGGER.exception("The library file could not be added")
            end = {"state": "failed"}
        try:
            self._path.unlink(missing_ok=True)
        finally:
            self.now = end  # last: from here on a new upload may write to the same path
