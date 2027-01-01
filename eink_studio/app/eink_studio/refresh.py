from __future__ import annotations

import asyncio
import io
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Settings
from .render import item_colour_style, render_flat, render_rgb
from .panels import combo_ids, draw_template
from .render.templates import TEMPLATE_SPECS
from .devices import (
    display_item,
    get_device_state,
    list_devices as get_devices,
)

from eink_studio import groups, ha_client, insights
from eink_studio.storage import _atomic_bytes, _read_json, file_lock

_LOGGER = logging.getLogger(__name__)


# After a failure: try again after a minute, then 2, 4, 8 … minutes, at most the item's own interval.
RETRY = timedelta(minutes=1)
# "Too many requests": leave the source alone for a while.
RATE_LIMIT_PAUSE = timedelta(minutes=30)
# Failing this long: say so on the image. Short hiccups, such as a Home Assistant restart, cost no refresh.
STALE_AFTER = timedelta(minutes=30)

_FAILURE_KEYS = ("source_refresh_failures", "source_refresh_failing_since", "source_refresh_retry_at")


def clear_failure(metadata: dict) -> None:
    """Forget that the item's source was failing."""
    for key in (*_FAILURE_KEYS, "stale_since"):
        metadata.pop(key, None)
    metadata["source_refresh_error"] = None


def retry_feed_items(settings: Settings, source: str = "ics") -> None:
    """A calendar feed or vault was connected: items that were failing on it need not wait for their next attempt."""
    for path in (settings.data_dir / "designs").glob("*/design.json"):
        metadata = _read_json(path, None)
        if not isinstance(metadata, dict) or not metadata.get("source_refresh_error"):
            continue
        if (metadata.get("source_refresh") or {}).get(source):
            metadata.pop("source_refresh_attempt_at", None)
            _write_metadata(path.parent, metadata)


def _moment(value) -> datetime | None:
    try:
        return datetime.fromisoformat(value).astimezone()
    except (ValueError, TypeError):
        return None


def _is_due(metadata: dict, interval: timedelta, current: datetime) -> bool:
    attempt = _moment(metadata.get("source_refresh_attempt_at"))
    if attempt is None or attempt.date() != current.astimezone().date():
        return True  # a new day: dates, today's events and today's prices do not wait for the interval
    retry = _moment(metadata.get("source_refresh_retry_at"))
    return current >= (retry or attempt + interval)


def _note_failure(metadata: dict, err: Exception, interval: timedelta, current: datetime) -> None:
    failures = int(metadata.get("source_refresh_failures") or 0) + 1
    codes = {getattr(err, "status_code", None), getattr(err.__cause__, "code", None)}
    # The exponent is capped: the interval, at most a day, is reached long before.
    pause = RATE_LIMIT_PAUSE if 429 in codes else min(RETRY * 2 ** min(failures - 1, 12), interval)
    metadata["source_refresh_attempt_at"] = current.isoformat()
    metadata["source_refresh_error"] = str(getattr(err, "detail", None) or err or "Unknown error")[:200]
    metadata["source_refresh_failures"] = failures
    metadata["source_refresh_retry_at"] = (current + pause).isoformat()
    metadata.setdefault("source_refresh_failing_since", current.isoformat())


def _write_metadata(folder: Path, metadata: dict) -> None:
    _atomic_bytes(folder / "design.json", json.dumps(metadata, ensure_ascii=False, indent=2).encode())


def _render_item(
    settings: Settings, folder: Path, metadata: dict, values: dict, current: datetime, stale_since: str | None
) -> None:
    """Draw the item again, save it and put it on the screens that show it."""
    image = draw_template(folder.parent, metadata["template"], values, stale_since=stale_since)
    photo = metadata.get("type") == "photo"
    result = (render_rgb if photo else render_flat)(image.tobytes(), item_colour_style(metadata))
    metadata["template_values"] = values
    metadata["config"] = values
    metadata["updated_at"] = current.astimezone(timezone.utc).isoformat()
    if stale_since:
        metadata["stale_since"] = stale_since
    _atomic_bytes(folder / "frame.bin", result.frame)
    _atomic_bytes(folder / "preview.png", result.preview_png())
    if not photo:
        clean = io.BytesIO()
        image.save(clean, format="PNG", optimize=True)
        _atomic_bytes(folder / "source.png", clean.getvalue())
    _write_metadata(folder, metadata)
    show_again(settings, metadata)


def show_again(settings: Settings, metadata: dict, only: set[str] | None = None) -> None:
    """An item has a new picture: put it on the screens and in the combinations that show it. With `only`, just
    these screens got one."""
    for device in get_devices(settings):
        if only is not None and device["id"] not in only:
            continue
        state = get_device_state(settings, device["id"])
        current_item = state.get("current_item") or state.get("current_design") or {}
        if current_item.get("id") == metadata.get("id"):
            assignment = device.get("assignment") or {"type": "item", "item_id": metadata["id"]}
            display_item(
                settings,
                device["id"],
                metadata,
                assignment=assignment,
                slice_info=groups.share(assignment, metadata),
                redraw=True,
            )
    if metadata["template"] != "combo" and only is None:
        redraw_combinations(settings, metadata["id"])


# Items that add words of their own. A combination is drawn again with its parts.
WORDED = {
    "agenda",
    "birthdays",
    "countdown",
    "energy",
    "notification",
    "obsidian",
    "prices",
    "reminders",
    "rooms",
    "sensor",
    "waste",
    "weather",
    "weather_calendar",
    "weekly_menu",
}


def redraw_worded_items(settings: Settings) -> None:
    """Another language was chosen: draw every item with words of its own again."""
    for path in (settings.data_dir / "designs").glob("*/design.json"):
        with file_lock(path):
            metadata = _read_json(path, None)
            if not isinstance(metadata, dict) or metadata.get("template") not in WORDED:
                continue
            values = metadata.get("config") or metadata.get("template_values") or {}
            try:
                now, stale = datetime.now().astimezone(), metadata.get("stale_since")
                _render_item(settings, path.parent, metadata, values, now, stale)
            except Exception:  # noqa: BLE001 - its last good image stays
                _LOGGER.exception("Could not draw %s again", metadata.get("id"))


def redraw_combinations(settings: Settings, design_id: str) -> None:
    """An item changed: draw the combinations it is part of again, also on the screens that show them."""
    for path in (settings.data_dir / "designs").glob("*/design.json"):
        metadata = _read_json(path, None)
        if not isinstance(metadata, dict) or metadata.get("template") != "combo":
            continue
        values = metadata.get("config") or {}
        if design_id not in combo_ids(values):
            continue
        try:
            _render_item(settings, path.parent, metadata, values, datetime.now().astimezone(), None)
        except Exception:  # noqa: BLE001 - its last good image stays
            _LOGGER.exception("Could not draw combination %s again", metadata.get("id"))


# Without a source these change too, once a day.
DATED = {"birthdays", "countdown", "waste", "weekly_menu"}


def _redraw_on_a_new_day(settings: Settings, folder: Path, metadata: dict, current: datetime) -> None:
    drawn = _moment(metadata.get("updated_at"))
    if metadata.get("template") not in DATED or drawn is None or drawn.date() == current.astimezone().date():
        return
    with file_lock(folder / "design.json"):
        if _read_json(folder / "design.json", None) != metadata:
            return
        values = metadata.get("config") or metadata.get("template_values") or {}
        try:
            _render_item(settings, folder, metadata, values, current, None)
        except Exception:  # noqa: BLE001 - the last good image stays
            _LOGGER.exception("Could not draw %s for a new day", metadata.get("id"))


async def _refresh_dynamic_designs(settings: Settings, now: datetime | None = None) -> None:
    """Refresh live items from HA or ICS. Screens are only touched when the content changed, a new day began
    (dates and the highlighted day) or the source has been failing for STALE_AFTER."""
    root = settings.data_dir / "designs"
    if not root.is_dir():
        return
    current = now or datetime.now().astimezone()
    for folder in root.iterdir():
        if folder.is_dir():
            await _refresh_item(settings, folder, current)


async def _refresh_item(settings: Settings, folder: Path, current: datetime, asked: bool = False) -> None:
    """Bring one item up to date when it is time for it, or at once when someone `asked`."""
    metadata = _read_json(folder / "design.json", None)
    if not isinstance(metadata, dict):
        return
    refresh = metadata.get("source_refresh")
    if not isinstance(refresh, dict) or not refresh.get("enabled"):
        _redraw_on_a_new_day(settings, folder, metadata, current)
        return
    interval = timedelta(minutes=int(refresh.get("interval_minutes", 60)))
    if not asked and not _is_due(metadata, interval, current):
        return

    template_id = metadata.get("template")
    if not template_id or not any(item["id"] == template_id and item.get("live") for item in TEMPLATE_SPECS):
        return
    shown = dict(metadata.get("config") or metadata.get("template_values") or {})
    drawn_at = _moment(metadata.get("updated_at"))
    values, failure = None, None
    try:
        values = await ha_client._live_values(settings, template_id, dict(shown), refresh, current)
    except Exception as err:  # noqa: BLE001 - preserve current design if one data source fails
        failure = err
    with file_lock(folder / "design.json"):
        if _read_json(folder / "design.json", None) != metadata:
            return  # changed or deleted while the source answered; the next round starts from that
        try:
            if failure:
                raise failure
            new_day = drawn_at is None or drawn_at.date() != current.astimezone().date()
            changed = values != shown or new_day or bool(metadata.get("stale_since"))
            updated = dict(metadata)
            clear_failure(updated)
            updated["source_refresh_attempt_at"] = current.isoformat()
            updated["source_refreshed_at"] = current.isoformat()
            insights.updated(settings, folder.name, insights.source_of(refresh), True)
            if changed:
                _render_item(settings, folder, updated, values, current, None)
            else:
                _write_metadata(folder, updated)
        except Exception as err:  # noqa: BLE001 - preserve current design if one data source fails
            _source_failed(settings, folder, metadata, shown, err, interval, current)


# A frame gives up after 10 seconds, and a source can take that long.
ASKED_WAITS = 5
_asked: set[asyncio.Task] = set()


async def refresh_shown(settings: Settings, device_id: str) -> None:
    """*Refresh the content now*: ask the sources of what this screen shows again, or of the parts of a combination.
    A source that is slow goes on in the background; its content comes at the next check-in."""
    shown = (get_device_state(settings, device_id).get("current_item") or {}).get("id")
    root = settings.data_dir / "designs"
    metadata = _read_json(root / shown / "design.json", None) if shown else None
    if not isinstance(metadata, dict):
        return
    combined = metadata.get("template") == "combo"
    ids = combo_ids(metadata.get("config")) if combined else [shown]
    now = datetime.now().astimezone()
    jobs = {
        asyncio.create_task(_refresh_item(settings, root / id_, now, asked=True))
        for id_ in dict.fromkeys(ids)
        if id_ and (root / id_).is_dir()
    }
    if jobs:
        _asked.update(jobs)  # or a job that nothing refers to could be cleaned away
        for job in jobs:
            job.add_done_callback(_asked.discard)
        await asyncio.wait(jobs, timeout=ASKED_WAITS)


def _source_failed(settings, folder: Path, metadata: dict, shown: dict, err, interval, current) -> None:
    _LOGGER.warning("Source refresh failed for design %s: %s", metadata.get("id"), err)
    _note_failure(metadata, err, interval, current)
    insights.updated(settings, folder.name, insights.source_of(metadata["source_refresh"]), False)
    _write_metadata(folder, metadata)
    failing_since = _moment(metadata["source_refresh_failing_since"]) or current
    since = metadata.get("source_refreshed_at") or metadata.get("updated_at")
    if metadata.get("stale_since") or not since or current - failing_since < STALE_AFTER:
        return
    try:
        _render_item(settings, folder, metadata, shown, current, since)
    except Exception:  # noqa: BLE001 - the last good image stays
        _LOGGER.exception("Could not mark design %s as not updated", metadata.get("id"))
