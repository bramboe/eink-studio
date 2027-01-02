"""Persistent playlists and automation rules for local playback."""

from __future__ import annotations

import math
import re
import uuid
from datetime import datetime, time
from typing import Any

from fastapi import HTTPException

from .config import Settings
from .storage import _read_json as _read, write_json as _write, transaction

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_ID = re.compile(r"^[0-9a-f]{32}$")
_ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
_DEVICE_ID = re.compile(r"^[a-z0-9-]{1,64}$")


def _valid_time(value: Any, label: str, *, optional: bool = False) -> str | None:
    if optional and (value is None or value == ""):
        return None
    if not isinstance(value, str) or not _TIME.fullmatch(value):
        raise HTTPException(422, f"{label} must use the HH:MM format")
    return value


def _known_design(settings: Settings, design_id: Any) -> bool:
    if not isinstance(design_id, str) or not _ID.fullmatch(design_id):
        return False
    return (settings.data_dir / "designs" / design_id / "design.json").is_file()


def _known_devices(settings: Settings, raw: Any, *, default: list[str] | None = None) -> list[str]:
    values = default if raw is None else raw
    if (
        not isinstance(values, list)
        or len(values) > 32
        or any(not isinstance(value, str) or not _DEVICE_ID.fullmatch(value) for value in values)
    ):
        raise HTTPException(422, "Choose valid target screens")
    inventory = _read(settings.data_dir / "devices.json", None)
    known = {item.get("id") for item in inventory} if isinstance(inventory, list) else {"simulator"}
    if any(value not in known for value in values):
        raise HTTPException(422, "One or more selected screens do not exist")
    return list(dict.fromkeys(values))


def _enabled(value: Any) -> bool:
    if not isinstance(value, bool):
        raise HTTPException(422, "enabled must be true or false")
    return value


def _quiet_hours(payload: dict, existing: dict | None) -> dict[str, str | None]:
    """Both or none: with one of the two there would be no quiet hours, and nothing would say so."""
    hours = {
        key: _valid_time(payload.get(key, (existing or {}).get(key)), label, optional=True)
        for key, label in (("quiet_start", "Quiet hours start"), ("quiet_end", "Quiet hours end"))
    }
    if bool(hours["quiet_start"]) != bool(hours["quiet_end"]):
        raise HTTPException(422, "Enter both a start and an end time for the quiet hours")
    return hours


def in_hours(moment: datetime, start: str | None, end: str | None) -> bool:
    """Is this moment within these hours? They can go past midnight."""
    if not start or not end or start == end:
        return False
    clock, first, last = moment.time(), time.fromisoformat(start), time.fromisoformat(end)
    return first <= clock < last if first < last else clock >= first or clock < last


def _days(raw: Any) -> list[int]:
    """The days something counts on, Monday is 0. None: every day."""
    days = list(range(7)) if raw is None else raw
    if not isinstance(days, list) or not days or any(type(d) is not int or not 0 <= d <= 6 for d in days):
        raise HTTPException(422, "Choose at least one day")
    return sorted(set(days))


def _item_settings(raw: Any, ids: list[str]) -> dict[str, dict]:
    """What differs per item: {item id: {"when": {days, from, to}, "seconds", "skip_empty"}}.

    Only what is set is kept; settings of an item that left the playlist go with it."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise HTTPException(422, "Item settings must be an object")
    kept = {}
    for item_id in ids:
        own = raw.get(item_id)
        if own is None:
            continue
        if not isinstance(own, dict):
            raise HTTPException(422, "Item settings must be an object")
        clean: dict[str, Any] = {}
        when = own.get("when")
        if when is not None:
            if not isinstance(when, dict):
                raise HTTPException(422, "Choose when the item shows")
            days = _days(when.get("days"))
            start = _valid_time(when.get("from"), "From", optional=True)
            end = _valid_time(when.get("to"), "To", optional=True)
            if bool(start) != bool(end):
                raise HTTPException(422, "Enter both a start and an end time")
            if start and start == end:
                raise HTTPException(422, "The start and end time cannot be the same")
            if start or len(days) < 7:
                clean["when"] = {"days": days, "from": start, "to": end}
        seconds = own.get("seconds")
        if seconds is not None:
            if type(seconds) is not int or not 60 <= seconds <= 604800:
                raise HTTPException(422, "An item stays between 60 seconds and 7 days")
            clean["seconds"] = seconds
        if own.get("skip_empty"):
            clean["skip_empty"] = True
        if clean:
            kept[item_id] = clean
    return kept


def list_playlists(settings: Settings) -> list[dict]:
    return _read(settings.data_dir / "playlists.json", [])


@transaction("playlists.json")
def save_playlist(settings: Settings, payload: dict, playlist_id: str | None = None) -> dict:
    name = payload.get("name")
    ids = payload.get("design_ids", payload.get("item_ids"))
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise HTTPException(422, "Enter a playlist name of up to 80 characters")
    if not isinstance(ids, list) or not ids or len(ids) > 100:
        raise HTTPException(422, "Select one or more items")
    if any(not isinstance(item, str) for item in ids):
        raise HTTPException(422, "One or more selected items do not exist")
    if len(set(ids)) != len(ids) or any(not _known_design(settings, item) for item in ids):
        raise HTTPException(422, "One or more selected items do not exist")
    try:
        interval = int(payload.get("interval_seconds", 3600))
    except (TypeError, ValueError) as err:
        raise HTTPException(422, "Interval must be a number") from err
    if not 60 <= interval <= 604800:
        raise HTTPException(422, "Interval must be between 60 seconds and 7 days")

    current = list_playlists(settings)
    existing = (
        next((entry for entry in current if entry.get("id") == playlist_id), None) if playlist_id else None
    )
    if playlist_id and existing is None:
        raise HTTPException(404, "Playlist not found")
    targets = _known_devices(
        settings,
        payload.get("target_device_ids"),
        default=existing.get("target_device_ids", []) if existing else [],
    )
    order = payload.get("order", (existing or {}).get("order", "listed"))
    if order not in ("listed", "shuffled"):
        raise HTTPException(422, "Play the items in order or shuffled")
    saved = {
        "id": playlist_id or uuid.uuid4().hex,
        "name": name.strip(),
        "design_ids": ids,
        "interval_seconds": interval,
        "order": order,
        "item_settings": _item_settings(
            payload.get("item_settings", (existing or {}).get("item_settings")), ids
        ),
        "target_device_ids": targets,
        **_quiet_hours(payload, existing),
        "enabled": _enabled(payload.get("enabled", existing.get("enabled", True) if existing else True)),
        "example": bool(payload.get("example", existing.get("example", False) if existing else False)),
        "position": int(existing.get("position", 0)) % len(ids) if existing else 0,
        "updated_at": datetime.now().astimezone().isoformat(),
    }
    if existing:
        current[current.index(existing)] = saved
    else:
        current.append(saved)
    _write(settings.data_dir / "playlists.json", current)
    return saved


@transaction("playlists.json")
def delete_playlist(settings: Settings, playlist_id: str) -> None:
    current = list_playlists(settings)
    kept = [entry for entry in current if entry.get("id") != playlist_id]
    if len(kept) == len(current):
        raise HTTPException(404, "Playlist not found")
    _write(settings.data_dir / "playlists.json", kept)
    inventory_path = settings.data_dir / "devices.json"
    inventory = _read(inventory_path, [])
    changed = False
    for device in inventory if isinstance(inventory, list) else []:
        assignment = device.get("assignment") or {}
        if assignment.get("type") == "playlist" and assignment.get("playlist_id") == playlist_id:
            device["assignment"] = None
            changed = True
    if changed:
        _write(inventory_path, inventory)


# How long a rule shows its item, in seconds.
DURATIONS = (60, 120, 600, 1800, 3600, 7200, 14400)
# How long something can have to be so before a rule goes off: at most a day.
LONGEST_WAIT = 24 * 60
# A rule for a waste item can follow the dates in it, in place of days of the week.
WASTE_DAYS = ("day_before", "day_of")


def _level(value: Any) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise HTTPException(422, "Enter a number to compare with")
    return int(value) if float(value).is_integer() else value


def _trigger(raw: Any) -> dict:
    """What a rule waits for: a time, on some days, or entities that get a state or pass a number."""
    if not isinstance(raw, dict) or raw.get("type") not in {"time", "state"}:
        raise HTTPException(422, "Choose a time or Home Assistant state trigger")
    if raw["type"] == "time":
        trigger = {"type": "time", "at": _valid_time(raw.get("at"), "Time")}
        until = _valid_time(raw.get("until"), "Until", optional=True)
        if until == trigger["at"]:
            raise HTTPException(422, "The start and end time cannot be the same")
        if until:
            trigger["until"] = until
        if raw.get("waste") is not None:
            if raw["waste"] not in WASTE_DAYS:
                raise HTTPException(422, "Choose the day before the collection, or the day itself")
            return {**trigger, "waste": raw["waste"]}
        days = _days(raw.get("days"))
        return {**trigger, **({"days": days} if len(days) < 7 else {})}
    entities = raw.get("entity_ids") or [raw.get("entity_id")]
    if (
        not isinstance(entities, list)
        or len(entities) > 50
        or any(not isinstance(value, str) or not _ENTITY_ID.fullmatch(value) for value in entities)
    ):
        raise HTTPException(422, "Enter a Home Assistant entity and target state")
    wanted = {key: raw[key] for key in ("to_state", "above", "below") if raw.get(key) is not None}
    if len(wanted) != 1:
        raise HTTPException(422, "Choose one state, or a number to go above or below")
    if "to_state" in wanted:
        if not isinstance(wanted["to_state"], str) or not wanted["to_state"]:
            raise HTTPException(422, "Enter a Home Assistant entity and target state")
    else:
        wanted = {key: _level(value) for key, value in wanted.items()}
    match = raw.get("match", "any")
    if match not in ("any", "all"):
        raise HTTPException(422, "Choose any or all of the entities")
    minutes = raw.get("for_minutes") or 0
    if type(minutes) is not int or not 0 <= minutes <= LONGEST_WAIT:
        raise HTTPException(422, "Choose how long it has to be so, in minutes: at most a day")
    if minutes:
        wanted["for_minutes"] = minutes
    entities = list(dict.fromkeys(entities))
    if len(entities) == 1:
        return {"type": "state", "entity_id": entities[0], **wanted}
    return {"type": "state", "entity_ids": entities, "match": match, **wanted}


def _lasts(at: str, until: str) -> int:
    """The seconds from one time of day to the next time it is `until`, on the clock on the wall."""
    start, end = (int(clock[:2]) * 60 + int(clock[3:]) for clock in (at, until))
    return (end - start) % (24 * 60) * 60


def trigger_entities(trigger: dict) -> list[str]:
    """The Home Assistant entities a rule listens to; none for a time of day."""
    if trigger.get("type") != "state":
        return []
    return trigger.get("entity_ids") or [trigger["entity_id"]]


def list_rules(settings: Settings) -> list[dict]:
    return _read(settings.data_dir / "rules.json", [])


@transaction("rules.json")
def save_rule(settings: Settings, payload: dict, rule_id: str | None = None) -> dict:
    name = payload.get("name")
    design_id = payload.get("design_id", payload.get("item_id"))
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise HTTPException(422, "Enter a rule name of up to 80 characters")
    if not _known_design(settings, design_id):
        raise HTTPException(422, "The linked item does not exist")
    trigger = _trigger(payload.get("trigger"))
    current = list_rules(settings)
    existing = next((entry for entry in current if entry.get("id") == rule_id), None) if rule_id else None
    if rule_id and existing is None:
        raise HTTPException(404, "Rule not found")
    if trigger.get("waste"):
        item = _read(settings.data_dir / "designs" / design_id / "design.json", None) or {}
        if item.get("template") != "waste":
            raise HTTPException(422, "Only an item with waste collection knows when a bin goes out")
    duration = payload.get("duration", existing.get("duration", 600) if existing else 600)
    if trigger.get("until"):
        duration = _lasts(trigger["at"], trigger["until"])
    elif duration == "until_change":
        if trigger["type"] != "state":
            raise HTTPException(
                422, "Until the state changes is only available for a Home Assistant state trigger"
            )
    elif duration != "until_press" and (type(duration) is not int or duration not in DURATIONS):
        raise HTTPException(
            422,
            "Choose a duration of 1, 2, 10 or 30 minutes, 1, 2 or 4 hours, until the state changes, or until "
            "someone presses the button",
        )
    targets = _known_devices(
        settings,
        payload.get("target_device_ids"),
        default=existing.get("target_device_ids", ["simulator"]) if existing else ["simulator"],
    )
    enabled = _enabled(payload.get("enabled", existing.get("enabled", True) if existing else True))
    if enabled and not targets:
        raise HTTPException(422, "Choose a screen for this rule, or save it switched off")
    hours = _quiet_hours(payload, existing)
    if trigger["type"] == "time":
        at = datetime.combine(datetime.min, time.fromisoformat(trigger["at"]))
        if in_hours(at, hours["quiet_start"], hours["quiet_end"]):
            raise HTTPException(
                422, f"{trigger['at']} is within the quiet hours of this rule, so it would never run"
            )
    saved = {
        "id": rule_id or uuid.uuid4().hex,
        "name": name.strip(),
        "design_id": design_id,
        "trigger": trigger,
        "target_device_ids": targets,
        "duration": duration,
        "enabled": enabled,
        "example": bool(payload.get("example", existing.get("example", False) if existing else False)),
        **hours,
        "updated_at": datetime.now().astimezone().isoformat(),
    }
    if existing:
        current[current.index(existing)] = saved
    else:
        current.append(saved)
    _write(settings.data_dir / "rules.json", current)
    return saved


@transaction("rules.json")
def delete_rule(settings: Settings, rule_id: str) -> None:
    current = list_rules(settings)
    kept = [entry for entry in current if entry.get("id") != rule_id]
    if len(kept) == len(current):
        raise HTTPException(404, "Rule not found")
    _write(settings.data_dir / "rules.json", kept)
