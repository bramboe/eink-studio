"""A photo item that is filled from an iCloud shared album and moves on to another photo by itself.

It is an ordinary photo item, so framing, passe-partout and colours work as always. `album` in its
design.json says how it changes; the link, which opens the album, stays in album.json beside it."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from eink_studio import icloud
from eink_studio.config import Settings
from eink_studio.designs_store import _store_design, photo_pair
from eink_studio.icloud import Album, AlbumError, Photo
from eink_studio.panels import DEFAULT_PANEL, PANELS, photo_picture
from eink_studio.refresh import _is_due, _note_failure, _write_metadata, clear_failure, show_again
from eink_studio.render import HEIGHT, WIDTH, item_colour_style, render_rgb
from eink_studio.storage import _atomic_bytes, _read_json

_LOGGER = logging.getLogger(__name__)

ORDERS = ("shuffle", "in_order", "newest")
# A photo that cannot be read is passed over, but not a whole album in one go.
TRIES = 3


def clean_settings(order: object, interval: object) -> dict:
    if order not in ORDERS:
        raise ValueError("Choose the order of the photos")
    if isinstance(interval, bool) or not isinstance(interval, int) or not 15 <= interval <= 10080:
        raise ValueError("Choose between 15 minutes and a week for the next photo")
    return {"order": order, "interval_minutes": interval}


def _save_state(folder: Path, state: dict) -> None:
    temporary = folder / "album.json.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(state, stream)
    temporary.replace(folder / "album.json")


def choose(photos: list[Photo], order: str, shown: str | None, seen: list[str]) -> Photo:
    """The photo to show next; the one on the screen when there is no other."""
    if order == "newest":
        return max(photos, key=lambda photo: photo.added)
    keys = [photo.key for photo in photos]
    if order == "in_order":
        return photos[(keys.index(shown) + 1) % len(photos)] if shown in keys else photos[0]
    fresh = [photo for photo in photos if photo.key not in seen and photo.key != shown]
    return random.choice(fresh or [photo for photo in photos if photo.key != shown] or photos)


def _pick(link: str, album: Album, order: str, state: dict):
    """(the photo, its library picture, its original), or (photo, None, None) when it is shown already."""
    shown, seen, left = state.get("shown"), list(state.get("seen") or []), list(album.photos)
    at, problem = shown, None
    for _ in range(min(TRIES, len(left))):
        photo = choose(left, order, at, seen)
        if photo.key == shown:
            return photo, None, None
        try:
            return photo, *photo_pair(icloud.fetch_photo(link, album, photo))
        except AlbumError as err:
            problem = err
        except Exception as err:  # noqa: BLE001 - not a picture we can read
            problem = AlbumError("A photo in this album could not be read")
            problem.__cause__ = err
        if order == "in_order":
            at = photo.key  # keep its place, so the next one follows it
            seen.append(photo.key)
        else:
            left = [item for item in left if item.key != photo.key]
        if not left:
            break
    raise problem or AlbumError("There are no photos in this album yet")


def _next_state(state: dict, album: Album, photo: Photo) -> dict:
    keys = {item.key for item in album.photos}
    seen = [key for key in state.get("seen") or [] if key in keys and key != photo.key] + [photo.key]
    return {**state, "shown": photo.key, "seen": [photo.key] if len(seen) >= len(keys) else seen}


async def create(settings: Settings, link: str, name: str | None, order: str, interval: int) -> dict:
    chosen = clean_settings(order, interval)
    icloud.parse_link(link)
    link = link.strip()
    album = await asyncio.to_thread(icloud.read_album, link)
    photo, small, large = await asyncio.to_thread(_pick, link, album, order, {})

    def store() -> dict:
        metadata = _store_design(
            settings,
            " ".join((name or album.title).split())[:80] or "Shared album",
            None,
            template_id="photo",
            template_values={},
            source_image=small,
            original_image=large,
            design_type="photo",
        )
        folder = settings.data_dir / "designs" / metadata["id"]
        now = datetime.now(timezone.utc).isoformat()
        metadata["album"] = {**chosen, "title": album.title[:200], "count": len(album.photos)}
        metadata["source_refresh_attempt_at"] = metadata["source_refreshed_at"] = now
        _save_state(folder, _next_state({"link": link}, album, photo))
        _write_metadata(folder, metadata)
        return metadata

    return await asyncio.to_thread(store)


def _png(image) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _put_photo(folder: Path, metadata: dict, large) -> dict[str, bytes]:
    """The item's files with another photo in it. Framing belonged to the old photo; the rest stays."""
    metadata.pop("crop", None)
    style = item_colour_style(metadata)
    colours = PANELS[DEFAULT_PANEL]["colours"]
    picture = photo_picture(large, "landscape", metadata, (WIDTH, HEIGHT), colours, style)
    result = render_rgb(picture.tobytes(), style)
    return {
        "original.png": _png(large),
        "source.png": _png(picture),
        "frame.bin": result.frame,
        "preview.png": result.preview_png(),
    }


async def next_photo(settings: Settings, folder: Path, current: datetime) -> dict:
    """Look in the album again and show the next photo. Screens are left alone when it is the same one."""
    state = _read_json(folder / "album.json", None)
    metadata = _read_json(folder / "design.json", None)
    if not isinstance(state, dict) or not isinstance(metadata, dict) or not metadata.get("album"):
        raise AlbumError("This item has no album")
    order = metadata["album"].get("order", "shuffle")
    album = await asyncio.to_thread(icloud.read_album, state["link"])
    photo, _, large = await asyncio.to_thread(_pick, state["link"], album, order, state)
    metadata = _read_json(folder / "design.json", None)  # it may have been changed or deleted meanwhile
    if not isinstance(metadata, dict) or not metadata.get("album"):
        raise AlbumError("This item has no album")
    files = await asyncio.to_thread(_put_photo, folder, metadata, large) if large else {}
    if not folder.is_dir():
        raise AlbumError("This item was deleted")
    clear_failure(metadata)
    metadata["album"].update(title=album.title[:200], count=len(album.photos))
    metadata["source_refresh_attempt_at"] = metadata["source_refreshed_at"] = current.isoformat()
    for name, data in files.items():
        _atomic_bytes(folder / name, data)
    if files:
        metadata["updated_at"] = current.astimezone(timezone.utc).isoformat()
    _save_state(folder, _next_state(state, album, photo))
    _write_metadata(folder, metadata)
    if files:
        show_again(settings, metadata)
    return metadata


async def refresh_albums(settings: Settings, now: datetime | None = None) -> None:
    """Give every album item whose time has come its next photo. Without iCloud the last photo stays."""
    current = now or datetime.now().astimezone()
    for path in (settings.data_dir / "designs").glob("*/album.json"):
        folder = path.parent
        metadata = _read_json(folder / "design.json", None)
        if not isinstance(metadata, dict) or not isinstance(metadata.get("album"), dict):
            continue
        interval = timedelta(minutes=int(metadata["album"].get("interval_minutes", 1440)))
        if not _is_due(metadata, interval, current):
            continue
        try:
            await next_photo(settings, folder, current)
        except Exception as err:  # noqa: BLE001 - one album must not stop the others
            _LOGGER.warning("Album of item %s: %s", metadata.get("id"), err)
            metadata = _read_json(folder / "design.json", None)
            if isinstance(metadata, dict):
                _note_failure(metadata, err, interval, current)
                _write_metadata(folder, metadata)
