"""What happened on each screen: a short history, newest last, kept beside the screen's state.

Every entry has `at` (UTC, ISO) and `kind`:

- added: the screen was added.
- shown: an item went onto the screen. `item` {id, name}; `via` says why: {playlist_id}, {rule_id},
  {press}, {turned}, {rule_ended} or {} (chosen by hand); `slice` for one part of a split picture.
- cleared: the screen was emptied.
- checkin: the screen checked in. Check-ins in a row become one entry with `count` and `first_at`.
- press: the button was pressed. `press` single/double/long and `action`.
- settings: settings were changed. `changes` maps each changed setting to its new value.
- renamed: `name` is the new name.
- restarted: the frame started again by itself. `why`, `doing` and `times`, see frame_restarts.py.

An entry that came from AI also has `by`: "ai".

Only the last MAX_ENTRIES are kept.
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .storage import _read_json, file_lock, write_json

MAX_ENTRIES = 300
# Who asks for what happens now; set around a tool call of AI (ai_tools.py).
ACTOR: ContextVar[str | None] = ContextVar("eink_studio_actor", default=None)


def _path(settings: Settings, device_id: str) -> Path:
    return settings.data_dir / "devices" / device_id / "activity.json"


def read(settings: Settings, device_id: str) -> list[dict]:
    entries = _read_json(_path(settings, device_id), [])
    return entries if isinstance(entries, list) else []


def record(settings: Settings, device_id: str, kind: str, **data) -> None:
    path = _path(settings, device_id)
    now = datetime.now(timezone.utc).isoformat()
    if kind != "checkin" and ACTOR.get():
        data["by"] = ACTOR.get()
    with file_lock(path):
        entries = read(settings, device_id)
        last = entries[-1] if entries else None
        if kind == "checkin" and last and last.get("kind") == "checkin":
            last["first_at"] = last.get("first_at", last["at"])
            last["count"] = int(last.get("count", 1)) + 1
            last["at"] = now
        else:
            entries.append({"at": now, "kind": kind, **data})
        write_json(path, entries[-MAX_ENTRIES:])


def count_since(settings: Settings, device_id: str, since: datetime) -> int:
    """How many entries started at or after `since` (merged check-ins count once)."""
    stamp = since.astimezone(timezone.utc).isoformat()
    return sum(1 for entry in read(settings, device_id) if entry.get("at", "") >= stamp)
