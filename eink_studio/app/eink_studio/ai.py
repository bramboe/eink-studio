"""What AI may do in this app: off by default, then per part and per screen what the user ticks.

Every tool call is checked here on the server, whatever the client was told before. AI cannot change these
settings: no tool leads to them.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException

from .config import Settings
from .devices import list_devices
from .panels import combo_ids
from .schedule import list_playlists, list_rules
from .storage import _read_json, file_lock, transaction, write_json

SETTINGS_FILE, CHANGES_FILE = "ai.json", "ai-changes.json"
KEEP_CHANGES = 50
# What the user can switch on, each on its own. Looking at the library and the chosen screens comes with "enabled".
PERMISSIONS = {
    "show": "Show items and playlists on screens",
    "notify": "Put messages on screens",
    "items": "Make and change items",
    "playlists": "Make and change playlists",
    "rules": "Prepare rules",
    "screens": "Change screen settings",
    "sources": "Look up your data",
}


def load(settings: Settings) -> dict:
    """The settings as saved. Anything unreadable counts as not allowed."""
    saved = _read_json(settings.data_dir / SETTINGS_FILE, {})
    saved = saved if isinstance(saved, dict) else {}
    allowed = saved.get("permissions")
    allowed = allowed if isinstance(allowed, dict) else {}
    screens = saved.get("screens")
    return {
        "enabled": saved.get("enabled") is True,
        "assist": saved.get("assist") is True,
        "permissions": {key: allowed.get(key) is True for key in PERMISSIONS},
        "screens": [value for value in screens if isinstance(value, str)]
        if isinstance(screens, list)
        else [],
    }


@transaction(SETTINGS_FILE)
def save(settings: Settings, payload: dict) -> dict:
    """Change what is in `payload`; the rest stays."""
    now = load(settings)
    if not payload or set(payload) - set(now):
        raise HTTPException(422, "Unknown AI setting")
    for key in ("enabled", "assist"):
        if key in payload:
            if type(payload[key]) is not bool:
                raise HTTPException(422, f"{key} must be true or false")
            now[key] = payload[key]
    if "permissions" in payload:
        wanted = payload["permissions"]
        if (
            not isinstance(wanted, dict)
            or set(wanted) - set(PERMISSIONS)
            or any(type(value) is not bool for value in wanted.values())
        ):
            raise HTTPException(422, "Unknown permission")
        now["permissions"].update(wanted)
    if "screens" in payload:
        known = {device["id"] for device in list_devices(settings)}
        wanted = payload["screens"]
        if not isinstance(wanted, list) or any(
            not isinstance(value, str) or value not in known for value in wanted
        ):
            raise HTTPException(422, "One or more selected screens do not exist")
        now["screens"] = list(dict.fromkeys(wanted))
    write_json(settings.data_dir / SETTINGS_FILE, now)
    return now


def changes(settings: Settings) -> list[dict]:
    """What AI changed, newest first."""
    saved = _read_json(settings.data_dir / CHANGES_FILE, [])
    return list(reversed(saved)) if isinstance(saved, list) else []


def note_change(settings: Settings, channel: str, text: str) -> None:
    path = settings.data_dir / CHANGES_FILE
    with file_lock(path):
        saved = _read_json(path, [])
        saved = saved if isinstance(saved, list) else []
        saved.append({"at": datetime.now(timezone.utc).isoformat(), "via": channel, "text": text})
        write_json(path, saved[-KEEP_CHANGES:])


class Reach:
    """Which screens a change would touch. Editing an item or playlist also changes every screen that shows it."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.devices = {device["id"]: device for device in list_devices(settings)}
        self.playlists = list_playlists(settings)
        self.rules = list_rules(settings)
        overrides = _read_json(settings.data_dir / "rule-runtime.json", {}).get("overrides", {})
        # What a screen has now, and what it returns to when something temporary ends.
        self.assigned = {
            id_: [device.get("assignment") or {}, (overrides.get(id_) or {}).get("assignment") or {}]
            for id_, device in self.devices.items()
        }

    def _buttons(self, key: str, wanted: set[str]) -> set[str]:
        return {
            id_
            for id_, device in self.devices.items()
            if any(choice.get(key) in wanted for choice in device["settings"]["button"].values())
        }

    def of_playlist(self, playlist_id: str) -> set[str]:
        playlist = next((p for p in self.playlists if p["id"] == playlist_id), {})
        found = set(playlist.get("target_device_ids", [])) & set(self.devices)
        found |= {
            id_
            for id_, assignments in self.assigned.items()
            if any(a.get("playlist_id") == playlist_id for a in assignments)
        }
        return found | self._buttons("playlist_id", {playlist_id})

    def of_rule(self, rule: dict) -> set[str]:
        return set(rule.get("target_device_ids", [])) & set(self.devices)

    def of_item(self, item_id: str) -> set[str]:
        ids = {item_id}
        for path in (self.settings.data_dir / "designs").glob("*/design.json"):
            other = _read_json(path, None) or {}
            if other.get("template") == "combo" and item_id in combo_ids(other.get("config")):
                ids.add(path.parent.name)
        found = self._buttons("item_id", ids)
        for id_, device in self.devices.items():
            shown = (device.get("current_item") or {}).get("id")
            if shown in ids or any(a.get("item_id") in ids for a in self.assigned[id_]):
                found.add(id_)
        for playlist in self.playlists:
            if ids & set(playlist.get("design_ids", [])):
                found |= self.of_playlist(playlist["id"])
        for rule in self.rules:
            if rule.get("design_id") in ids:
                found |= self.of_rule(rule)
        return found
