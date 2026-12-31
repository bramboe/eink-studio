"""One key per connected AI app. It opens the MCP address of this app and nothing else, not Home Assistant.

The key itself is shown once and not kept: only its SHA-256 is. That is enough for 256 random bits; a slow
hash is for passwords people think up.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from .config import Settings
from .storage import _read_json, transaction, write_json

KEYS_FILE = "ai-keys.json"
MAX_APPS, MAX_NAME = 20, 40
# "Last used" is for people. Not every call has to write to the SD card.
NOTE_USE_EVERY = timedelta(minutes=5)
BEARER = re.compile(r"[Bb]earer +(eink_[A-Za-z0-9_-]{43})")
FIELDS = ("id", "name", "created_at", "last_used", "hash")


def _load(settings: Settings) -> list[dict]:
    """The connected apps. Anything unreadable opens nothing."""
    saved = _read_json(settings.data_dir / KEYS_FILE, [])
    return [
        entry
        for entry in (saved if isinstance(saved, list) else [])
        if isinstance(entry, dict)
        and all(isinstance(entry.get(key), str) for key in FIELDS if key != "last_used")
        and isinstance(entry.get("last_used"), (str, type(None)))
    ]


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _public(entry: dict) -> dict:
    return {key: entry[key] for key in FIELDS if key != "hash"}


def apps(settings: Settings) -> list[dict]:
    return [_public(entry) for entry in _load(settings)]


@transaction(KEYS_FILE)
def add(settings: Settings, name) -> dict:
    """A new app with its key. This is the only time the key can be read."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > MAX_NAME or not name.isprintable():
        raise HTTPException(422, f"Give the app a name of at most {MAX_NAME} characters")
    saved = _load(settings)
    if any(entry["name"].casefold() == name.casefold() for entry in saved):
        raise HTTPException(409, f"There is already an app called {name}. Choose another name.")
    if len(saved) >= MAX_APPS:
        raise HTTPException(409, f"At most {MAX_APPS} apps can be connected. Remove one first.")
    key = "eink_" + secrets.token_urlsafe(32)
    entry = {
        "id": secrets.token_hex(8),
        "name": name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_used": None,
        "hash": _hash(key),
    }
    write_json(settings.data_dir / KEYS_FILE, [*saved, entry])
    return {"app": _public(entry), "key": key}


@transaction(KEYS_FILE)
def remove(settings: Settings, app_id: str) -> None:
    saved = _load(settings)
    left = [entry for entry in saved if entry["id"] != app_id]
    if len(left) == len(saved):
        raise HTTPException(404, "This app is not connected")
    write_json(settings.data_dir / KEYS_FILE, left)


@transaction(KEYS_FILE)
def opens(settings: Settings, authorization: str | None) -> bool:
    """Whether this Authorization header carries the key of a connected app."""
    given = BEARER.fullmatch(authorization or "")
    if not given:
        return False
    saved, wanted = _load(settings), _hash(given[1]).encode()
    found = next((e for e in saved if hmac.compare_digest(e["hash"].encode(), wanted)), None)
    if found is None:
        return False
    now = datetime.now(timezone.utc)
    if not _recent(found["last_used"], now):
        found["last_used"] = now.isoformat()
        write_json(settings.data_dir / KEYS_FILE, saved)
    return True


def _recent(last_used: str | None, now: datetime) -> bool:
    try:
        return abs(now - datetime.fromisoformat(last_used or "")) < NOTE_USE_EVERY
    except (TypeError, ValueError):
        return False
