"""How much everything is used: totals per day, kept for a year in the app's own data and sent nowhere.

`insights/<date>.json` holds one day, in the local time of the app. Numbers only, so days are simply added up:

- causes: panel refreshes by what caused them: playlist, data (the item changed), rule, or hand (also the button).
- screens: per screen refreshes, checkins, missed, presses, battery (percentage points used), `buttons` (presses
  by kind and by what they were set to do), `playlists` (refreshes a playlist caused) and `items` (shown: times it came on, seconds: how long it was on).
- items: edits, updates and failed updates per item.
- playlists: edits, and per item shown, seconds and skipped (its turn passed before the frame came for it).
- rules: runs and edits. sources: ok and failed updates. albums: per item how often each photo was picked.

`insights/state.json` holds what counting needs to go on: what is on every panel since when, when things were last
used, and since when an item or rule is known.

A frame fetches its picture when it checks in. So a refresh counts when the frame took the picture, not when the app
made it. A frame that goes on with its playlist by itself (ahead.py) counts at every turn it has. Counting never stops the app: a failure is logged and that is all.
"""

from __future__ import annotations

import hashlib
import logging
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from functools import wraps
from pathlib import Path

from .config import Settings
from .storage import _read_json, file_lock, write_json

_LOGGER = logging.getLogger(__name__)

KEEP_DAYS = 366
CAUSES = ("playlist", "data", "rule", "hand")
# A battery reading goes up and down a little by itself; more than this is charging.
CHARGED = 3


def _now() -> datetime:
    return datetime.now().astimezone()


def _folder(settings: Settings) -> Path:
    return settings.data_dir / "insights"


def _add(tree: dict, keys: tuple, amount: int) -> None:
    for key in keys[:-1]:
        tree = tree.setdefault(key, {})
    tree[keys[-1]] = tree.get(keys[-1], 0) + amount


class _Book:
    """The state and the days that are being changed."""

    def __init__(self, settings: Settings) -> None:
        self.folder, self.now = _folder(settings), _now()
        state = _read_json(self.folder / "state.json", {})
        self.state = state if isinstance(state, dict) else {}
        self.state.setdefault("since", self.now.isoformat())
        self.days: dict[str, dict] = {}

    def add(self, *keys, amount: int = 1, day: date | None = None) -> None:
        name = (day or self.now.date()).isoformat()
        if name not in self.days:
            kept = _read_json(self.folder / f"{name}.json", {})
            self.days[name] = kept if isinstance(kept, dict) else {}
        _add(self.days[name], keys, amount)

    def last(self, kind: str, key: str, *more) -> None:
        self.state.setdefault("last", {}).setdefault(kind, {})[key] = [self.now.isoformat(), *more]

    def panel(self, device_id: str) -> dict:
        return self.state.setdefault("screens", {}).setdefault(device_id, {})

    def settle(self, device_id: str) -> None:
        """Count the time what is on this panel was on it until now, to the days it was."""
        panel = self.panel(device_id)
        if not panel.get("item"):
            return
        at, item = datetime.fromisoformat(panel["since"]).astimezone(self.now.tzinfo), panel["item"]
        at = max(at, self.now - timedelta(days=KEEP_DAYS))
        while at < self.now:
            midnight = datetime.combine(at.date() + timedelta(days=1), time(), at.tzinfo)
            until = min(midnight, self.now)
            seconds = round((until - at).total_seconds())
            self.add("screens", device_id, "items", item, "seconds", amount=seconds, day=at.date())
            if panel.get("playlist"):
                keys = ("playlists", panel["playlist"], "items", item, "seconds")
                self.add(*keys, amount=seconds, day=at.date())
            at = until
        panel["since"] = self.now.isoformat()

    def save(self) -> None:
        today = self.now.date()
        if self.state.get("day") != today.isoformat():
            self.state["day"] = today.isoformat()
            self._forget(today - timedelta(days=KEEP_DAYS))
        for name, data in self.days.items():
            write_json(self.folder / f"{name}.json", data)
        write_json(self.folder / "state.json", self.state)

    def _forget(self, before: date) -> None:
        for path in self.folder.glob("????-??-??.json"):
            if path.stem < before.isoformat():
                path.unlink(missing_ok=True)
        for rows in self.state.get("last", {}).values():
            for key in [key for key, row in rows.items() if row[0][:10] < before.isoformat()]:
                del rows[key]


@contextmanager
def _open(settings: Settings):
    with file_lock(_folder(settings) / "state.json"):
        book = _Book(settings)
        yield book
        book.save()


def _counts(function):
    @wraps(function)
    def run(*args, **kwargs) -> None:
        try:
            function(*args, **kwargs)
        except Exception:  # noqa: BLE001 - counting must never stop what is being counted
            _LOGGER.exception("Could not count this for Insights")

    return run


def reason_for(via: dict, assignment: dict | None) -> dict:
    """Why an item is put on a screen, from the `via` of its activity: the cause and its playlist or rule."""
    if via.get("rule_id"):
        return {"cause": "rule", "rule": via["rule_id"]}
    playlist = via.get("playlist_id") or (assignment or {}).get("playlist_id")
    cause = "playlist" if via.get("playlist_id") else "rule" if via.get("rule_ended") else "hand"
    return {"cause": cause, **({"playlist": playlist} if playlist else {})}


@_counts
def passed(settings: Settings, device_id: str, item_id: str, reason: dict) -> None:
    """Another item takes this one's place. When the panel never had it, its turn in the playlist was skipped."""
    if reason.get("cause") != "playlist" or not reason.get("playlist"):
        return
    with _open(settings) as book:
        on = book.panel(device_id).get("item")
        if on and on != item_id:
            book.add("playlists", reason["playlist"], "items", item_id, "skipped")


@_counts
def refreshed(settings: Settings, device_id: str, item_id: str | None, reason: dict | None) -> None:
    """The panel got a new picture. Without an item: a blank one, a code to scan or one to tell frames apart."""
    reason = reason or {}
    with _open(settings) as book:
        book.settle(device_id)
        panel = book.panel(device_id)
        same = item_id is not None and panel.get("item") == item_id
        cause = "data" if same else reason.get("cause") or "hand"
        book.add("causes", cause)
        book.add("screens", device_id, "refreshes")
        if item_id is None:
            book.state["screens"][device_id] = {k: v for k, v in panel.items() if k == "battery"}
            return
        playlist = reason.get("playlist")
        if not same:
            book.add("screens", device_id, "items", item_id, "shown")
            if playlist:
                book.add("playlists", playlist, "items", item_id, "shown")
            if cause == "playlist" and playlist:
                book.add("screens", device_id, "playlists", playlist)
        book.last("items", item_id, device_id)
        panel.update(item=item_id, since=book.now.isoformat(), playlist=playlist)


@_counts
def checked_in(settings: Settings, device: dict, interval: timedelta, on_panel: dict | None) -> None:
    """A screen checked in. Only a real frame can miss one: it said itself when it would call (`next_checkin`).

    `on_panel` (item, reason) is what the frame has, for when counting begins while it already shows something."""
    with _open(settings) as book:
        device_id, due = device["id"], device.get("next_checkin")
        book.add("screens", device_id, "checkins")
        if on_panel is not None and due:
            late = (book.now - datetime.fromisoformat(due)) / interval
            if late >= 0.75:
                book.add("screens", device_id, "missed", amount=int(late + 0.25))
        panel = book.panel(device_id)
        if on_panel and on_panel.get("item") and not panel.get("item"):
            playlist = (on_panel.get("reason") or {}).get("playlist")
            panel.update(item=on_panel["item"], since=book.now.isoformat(), playlist=playlist)
        book.settle(device_id)


@_counts
def battery(settings: Settings, device_id: str, percent: int, charging: bool | None) -> None:
    with _open(settings) as book:
        panel = book.panel(device_id)
        base = panel.get("battery")
        if base is None or charging or percent > base + CHARGED:
            panel["battery"] = percent
        elif percent < base:
            book.add("screens", device_id, "battery", amount=base - percent)
            panel["battery"] = percent


@_counts
def pressed(settings: Settings, device_id: str, press: str, action: str) -> None:
    """Someone pressed the button: single, double or long, and what that was set to do."""
    with _open(settings) as book:
        book.add("screens", device_id, "presses")
        book.add("screens", device_id, "buttons", press, action)


@_counts
def edited(settings: Settings, kind: str, key: str) -> None:
    """Someone changed an item, playlist, rule or screen (`kind` in the plural)."""
    with _open(settings) as book:
        book.add(kind, key, "edits")


@_counts
def rule_ran(settings: Settings, rule_id: str) -> None:
    with _open(settings) as book:
        book.add("rules", rule_id, "runs")
        book.last("rules", rule_id)


def source_of(refresh: dict) -> str:
    """Where a live item gets its content, from its `source_refresh`."""
    if refresh.get("obsidian"):
        return "obsidian"
    if refresh.get("ics"):
        return "ics"
    return "weather" if refresh.get("weather_entity") or refresh.get("rain") else "home_assistant"


@_counts
def updated(settings: Settings, item_id: str, source: str, ok: bool) -> None:
    """A live item asked its source for news."""
    with _open(settings) as book:
        book.add("items", item_id, "updates" if ok else "failed")
        book.add("sources", source, "ok" if ok else "failed")
        if not ok:
            book.last("failures", source)


@_counts
def photos_picked(settings: Settings, item_id: str, keys: list[str]) -> None:
    with _open(settings) as book:
        for key in keys:
            short = hashlib.sha256(str(key).encode()).hexdigest()[:12]
            book.add("albums", item_id, "photos", short)


@_counts
def forget_screen(settings: Settings, device_id: str) -> None:
    """A screen was removed: what was on it no longer counts on. Its totals stay in the days."""
    with _open(settings) as book:
        book.settle(device_id)
        book.state.get("screens", {}).pop(device_id, None)


def _merge(total: dict, more: dict) -> None:
    for key, value in more.items():
        if isinstance(value, dict):
            _merge(total.setdefault(key, {}), value)
        else:
            total[key] = total.get(key, 0) + value


def read(settings: Settings, days: int, known: dict[str, list[str]]) -> dict:
    """The last `days` days, today included: every day's causes, everything added up, and the refreshes of as many
    days before that (None when counting began later). `known` names the items and rules there are now."""
    with _open(settings) as book:
        for device_id in list(book.state.get("screens", {})):
            book.settle(device_id)
        first = book.state.setdefault("first", {})
        for kind, ids in known.items():
            rows = first.get(kind, {})
            first[kind] = {key: rows.get(key) or book.now.isoformat() for key in ids}
    today, state = book.now.date(), book.state
    start = today - timedelta(days=days - 1)

    def load(day: date) -> dict:
        found = book.days.get(day.isoformat()) or _read_json(book.folder / f"{day.isoformat()}.json", {})
        return found if isinstance(found, dict) else {}

    total, per_day = {}, []
    for offset in range(days):
        day = start + timedelta(days=offset)
        data = load(day)
        _merge(total, data)
        causes = data.get("causes", {})
        per_day.append({"day": day.isoformat(), **{cause: causes.get(cause, 0) for cause in CAUSES}})
    before = None
    # The day counting began is not a whole one.
    if datetime.fromisoformat(state["since"]).date() < start - timedelta(days=days):
        earlier = (load(start - timedelta(days=offset + 1)) for offset in range(days))
        before = sum(sum(data.get("causes", {}).values()) for data in earlier)
    return {"now": book.now, "state": state, "total": total, "per_day": per_day, "before": before}
