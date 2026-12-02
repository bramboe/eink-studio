"""Persistent playlists and automation rules for local playback."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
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
    saved = {
        "id": playlist_id or uuid.uuid4().hex,
        "name": name.strip(),
        "design_ids": ids,
        "interval_seconds": interval,
        "target_device_ids": targets,
        "quiet_start": _valid_time(
            payload.get("quiet_start", existing.get("quiet_start") if existing else None),
            "Quiet hours start",
            optional=True,
        ),
        "quiet_end": _valid_time(
            payload.get("quiet_end", existing.get("quiet_end") if existing else None),
            "Quiet hours end",
            optional=True,
        ),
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
    trigger = payload.get("trigger")
    if not isinstance(trigger, dict) or trigger.get("type") not in {"time", "state"}:
        raise HTTPException(422, "Choose a time or Home Assistant state trigger")
    if trigger["type"] == "time":
        at = _valid_time(trigger.get("at"), "Time")
        trigger = {"type": "time", "at": at}
    else:
        entity_id, to_state = trigger.get("entity_id"), trigger.get("to_state")
        if (
            not isinstance(entity_id, str)
            or not _ENTITY_ID.fullmatch(entity_id)
            or not isinstance(to_state, str)
            or not to_state
        ):
            raise HTTPException(422, "Enter a Home Assistant entity and target state")
        trigger = {"type": "state", "entity_id": entity_id, "to_state": to_state}

    current = list_rules(settings)
    existing = next((entry for entry in current if entry.get("id") == rule_id), None) if rule_id else None
    if rule_id and existing is None:
        raise HTTPException(404, "Rule not found")
    duration = payload.get("duration", existing.get("duration", 600) if existing else 600)
    if duration != "until_change":
        if (
            isinstance(duration, bool)
            or not isinstance(duration, int)
            or duration not in {60, 120, 600, 1800}
        ):
            raise HTTPException(
                422, "Choose a duration of 1, 2, 10, or 30 minutes, or until the state changes"
            )
    elif trigger["type"] != "state":
        raise HTTPException(
            422, "Until the state changes is only available for a Home Assistant state trigger"
        )
    targets = _known_devices(
        settings,
        payload.get("target_device_ids"),
        default=existing.get("target_device_ids", ["simulator"]) if existing else ["simulator"],
    )
    saved = {
        "id": rule_id or uuid.uuid4().hex,
        "name": name.strip(),
        "design_id": design_id,
        "trigger": trigger,
        "target_device_ids": targets,
        "duration": duration,
        "enabled": _enabled(payload.get("enabled", existing.get("enabled", True) if existing else True)),
        "example": bool(payload.get("example", existing.get("example", False) if existing else False)),
        "quiet_start": _valid_time(
            payload.get("quiet_start", existing.get("quiet_start") if existing else None),
            "Quiet hours start",
            optional=True,
        ),
        "quiet_end": _valid_time(
            payload.get("quiet_end", existing.get("quiet_end") if existing else None),
            "Quiet hours end",
            optional=True,
        ),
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
