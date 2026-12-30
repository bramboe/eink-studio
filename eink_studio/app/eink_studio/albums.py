"""A photo item that is filled from an iCloud shared album and moves on to another photo by itself.

It is an ordinary photo item, so framing, passe-partout and colours work as always. `album` in its
design.json says how it changes; the link, which opens the album, stays in album.json beside it.

With the order PER_SCREEN every screen that shows the item has a photo of its own, in screens/<screen>/. The item's
own photo then is what the library shows, and what a combination or a picture split over screens uses."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from eink_studio import icloud, insights
from eink_studio.config import Settings
from eink_studio.designs_store import _store_design, photo_pair
from eink_studio.icloud import Album, AlbumError, Photo
from eink_studio.devices import list_devices as get_devices
from eink_studio.panels import DEFAULT_PANEL, PANELS, PER_SCREEN, photo_picture, screen_photo
from eink_studio.refresh import _is_due, _note_failure, _write_metadata, clear_failure, show_again
from eink_studio.render import HEIGHT, WIDTH, item_colour_style, render_rgb
from eink_studio.schedule import list_playlists, list_rules
from eink_studio.storage import _atomic_bytes, _read_json

_LOGGER = logging.getLogger(__name__)

ORDERS = ("shuffle", PER_SCREEN, "in_order", "newest")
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


def choose(
    photos: list[Photo], order: str, shown: str | None, seen: list[str], elsewhere: set[str] = frozenset()
) -> Photo:
    """The photo to show next; the one on the screen when there is no other. `elsewhere` are the photos on other
    screens: another one is better, even when it was seen before."""
    if order == "newest":
        return max(photos, key=lambda photo: photo.added)
    keys = [photo.key for photo in photos]
    if order == "in_order":
        return photos[(keys.index(shown) + 1) % len(photos)] if shown in keys else photos[0]
    others = [photo for photo in photos if photo.key != shown]
    free = [photo for photo in others if photo.key not in elsewhere] or others
    return random.choice([photo for photo in free if photo.key not in seen] or free or photos)


def _pick(link: str, album: Album, order: str, state: dict, elsewhere: set[str] = frozenset()):
    """(the photo, its library picture, its original), or (photo, None, None) when it is shown already."""
    shown, seen, left = state.get("shown"), list(state.get("seen") or []), list(album.photos)
    at, problem = shown, None
    for _ in range(min(TRIES, len(left))):
        photo = choose(left, order, at, seen, elsewhere)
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


def screens_with(settings: Settings, item_id: str) -> list[str]:
    """The screens that show this item now or in turn: by hand, in a playlist or by a rule. Not those that show
    a part of it, because together they are one picture."""
    playlists = [p for p in list_playlists(settings) if item_id in p.get("design_ids", [])]
    rules = [r for r in list_rules(settings) if r.get("enabled") and r.get("design_id") == item_id]
    named = {device_id for row in (*playlists, *rules) for device_id in row.get("target_device_ids") or []}
    found = []
    for device in get_devices(settings):
        assignment = device.get("assignment") or {}
        if assignment.get("slice"):
            continue
        if (
            device["id"] in named
            or assignment.get("item_id") == item_id
            or assignment.get("playlist_id") in {p["id"] for p in playlists}
            or (device.get("current_item") or {}).get("id") == item_id
        ):
            found.append(device["id"])
    return found


def _without_photo(settings: Settings, folder: Path, metadata: dict) -> list[str]:
    """Screens that should have a photo of their own, but were given this item only now."""
    if metadata["album"].get("order") != PER_SCREEN:
        return []
    return [
        device_id
        for device_id in screens_with(settings, metadata["id"])
        if screen_photo(folder, metadata, device_id) is None
    ]


def _pick_per_screen(link: str, album: Album, screens: dict[str, dict], elsewhere: set[str]) -> dict:
    """{screen: (photo, original as PNG or None when it stays)}, a different photo on each while there are enough."""
    picked, taken = {}, set(elsewhere)
    for device_id, state in screens.items():
        photo, _, large = _pick(link, album, PER_SCREEN, state, taken)
        taken.add(photo.key)
        picked[device_id] = (photo, _png(large) if large else None)
    return picked


def _keep_screen_photo(folder: Path, device_id: str, data: bytes) -> None:
    own = folder / "screens" / device_id
    own.mkdir(parents=True, exist_ok=True)
    _atomic_bytes(own / "original.png", data)
    for path in own.glob("panel-*"):
        path.unlink()  # drawn from the photo before


def _read_item(folder: Path) -> tuple[dict, dict]:
    state, metadata = _read_json(folder / "album.json", None), _read_json(folder / "design.json", None)
    if not isinstance(state, dict) or not isinstance(metadata, dict) or not metadata.get("album"):
        raise AlbumError("This item has no album")
    return state, metadata


async def next_photo(
    settings: Settings,
    folder: Path,
    current: datetime,
    *,
    link: str | None = None,
    chosen: dict | None = None,
) -> dict:
    """Look in the album again and show the next photo. Screens are left alone when it is the same one.

    With `link` the item moves to that album, with the settings in `chosen`; nothing changes when it cannot be
    read."""
    state, metadata = _read_item(folder)
    before = state["link"]
    if link:
        state = {"link": link}
    order = (chosen or metadata["album"]).get("order", "shuffle")
    album = await asyncio.to_thread(icloud.read_album, state["link"])
    photo, _, large = await asyncio.to_thread(_pick, state["link"], album, order, state)
    own, picked = {}, {}
    if order == PER_SCREEN:
        for device_id in screens_with(settings, metadata["id"]):
            own[device_id] = dict((state.get("screens") or {}).get(device_id) or {})
            if not (folder / "screens" / device_id / "original.png").is_file():
                own[device_id].pop("shown", None)
        picked = await asyncio.to_thread(_pick_per_screen, state["link"], album, own, set())
    _, metadata = _read_item(folder)  # it may have been changed or deleted meanwhile
    files = await asyncio.to_thread(_put_photo, folder, metadata, large) if large else {}
    if not folder.is_dir():
        raise AlbumError("This item was deleted")
    if _read_item(folder)[0]["link"] != before:
        return _read_item(folder)[1]  # it was given another album meanwhile, which has its own photo
    clear_failure(metadata)
    if link and metadata.get("name") == metadata["album"].get("title", "")[:80]:
        metadata["name"] = " ".join(album.title.split())[:80] or metadata["name"]
    metadata["album"].update(chosen or {})
    metadata["album"].update(title=album.title[:200], count=len(album.photos))
    metadata["source_refresh_attempt_at"] = metadata["source_refreshed_at"] = current.isoformat()
    for name, data in files.items():
        _atomic_bytes(folder / name, data)
    fresh = {device_id: data for device_id, (_, data) in picked.items() if data}
    for device_id, data in fresh.items():
        _keep_screen_photo(folder, device_id, data)
    for path in (folder / "screens").glob("*"):
        if path.name not in picked:
            shutil.rmtree(path, ignore_errors=True)  # this screen does not show the item anymore
    if files or fresh:
        metadata["updated_at"] = current.astimezone(timezone.utc).isoformat()
    state = _next_state(state, album, photo)
    state["screens"] = {key: _next_state(own[key], album, shown) for key, (shown, _) in picked.items()}
    _save_state(folder, state)
    _write_metadata(folder, metadata)
    insights.updated(settings, metadata["id"], "album", True)
    new = [photo.key] if files and order != PER_SCREEN else []
    insights.photos_picked(settings, metadata["id"], new + [picked[key][0].key for key in fresh])
    if files or fresh:
        show_again(settings, metadata)
    return metadata


async def _first_photos(settings: Settings, folder: Path, screens: list[str]) -> None:
    """Give screens that show the item only since now a photo of their own; the others keep theirs."""
    state, _ = _read_item(folder)
    known = state.get("screens") or {}
    elsewhere = {row.get("shown") for key, row in known.items() if key not in screens}
    own = {key: {"seen": (known.get(key) or {}).get("seen")} for key in screens}
    album = await asyncio.to_thread(icloud.read_album, state["link"])
    picked = await asyncio.to_thread(_pick_per_screen, state["link"], album, own, elsewhere)
    latest, metadata = _read_item(folder)
    if latest["link"] != state["link"] or metadata["album"].get("order") != PER_SCREEN:
        return
    latest["screens"] = dict(latest.get("screens") or {})
    for key, (photo, data) in picked.items():
        _keep_screen_photo(folder, key, data)
        latest["screens"][key] = _next_state(own[key], album, photo)
    _save_state(folder, latest)
    insights.photos_picked(settings, metadata["id"], [photo.key for photo, _ in picked.values()])
    show_again(settings, metadata, set(picked))


async def change(settings: Settings, folder: Path, chosen: dict, link: str | None) -> dict:
    """Other settings for an album item, and another album when a link is given."""
    state, metadata = _read_item(folder)
    if link and icloud.parse_link(link) != icloud.parse_link(state["link"]):
        now = datetime.now().astimezone()
        return await next_photo(settings, folder, now, link=link.strip(), chosen=chosen)
    shared_again = metadata["album"].get("order") == PER_SCREEN != chosen["order"]
    metadata["album"].update(chosen)
    if shared_again:
        shutil.rmtree(folder / "screens", ignore_errors=True)
        _save_state(folder, {**state, "screens": {}})
        metadata["updated_at"] = datetime.now(timezone.utc).isoformat()
    _write_metadata(folder, metadata)
    if shared_again:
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
        try:
            if _is_due(metadata, interval, current):
                await next_photo(settings, folder, current)
            elif not metadata.get("source_refresh_retry_at"):
                screens = _without_photo(settings, folder, metadata)
                if screens:
                    await _first_photos(settings, folder, screens)
        except Exception as err:  # noqa: BLE001 - one album must not stop the others
            _LOGGER.warning("Album of item %s: %s", metadata.get("id"), err)
            metadata = _read_json(folder / "design.json", None)
            if isinstance(metadata, dict):
                _note_failure(metadata, err, interval, current)
                insights.updated(settings, metadata["id"], "album", False)
                _write_metadata(folder, metadata)
