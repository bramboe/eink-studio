"""The bin: a deleted item stays there for thirty days, with what went along, and can come back.

Deleting an item also takes combinations and rules that cannot do without it, and its places in playlists.
All of that is kept in ``bin/<item>/``, so bringing the item back puts everything where it was.

A playlist or rule that is deleted by itself does not go in the bin. It is only kept for an hour, for *Undo* right after.
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException

from .config import Settings
from .designs_store import _design_path, _read_design
from .devices import list_devices
from .panels import combo_ids
from .schedule import _known_design, _write, delete_playlist, delete_rule, list_playlists, list_rules
from .storage import _read_json, file_lock, write_json

_LOGGER = logging.getLogger(__name__)

DAYS = 30


def _root(settings: Settings) -> Path:
    return settings.data_dir / "bin"


def _lock(settings: Settings):
    return file_lock(_root(settings))


def _entry(settings: Settings, item_id: str) -> dict | None:
    """What is known of a deleted item. None: it is not in the bin."""
    folder = _root(settings) / item_id
    entry = _read_json(folder / "bin.json", None)
    if not isinstance(entry, dict) or not (folder / "items" / item_id / "design.json").is_file():
        return None
    return entry


def _entry_or_404(settings: Settings, item_id: str) -> dict:
    _design_path(settings, item_id)  # only an item's own id is a folder name
    entry = _entry(settings, item_id)
    if entry is None:
        raise HTTPException(404, "This item is not in the bin anymore")
    return entry


def _save(settings: Settings, entry: dict) -> None:
    write_json(_root(settings) / entry["id"] / "bin.json", entry)


def _move(settings: Settings, item_id: str, start: Path, end: Path) -> None:
    end.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(settings.data_dir / "designs" / item_id / "design.json"):
        start.replace(end)


def delete_item(settings: Settings, item_id: str) -> None:
    """Move an item to the bin, with the combinations and rules that need it and its places in playlists.

    A playlist left with nothing to show goes too.
    """
    path = _design_path(settings, item_id)
    with _lock(settings):
        design = _read_design(path)
        gone = {item_id}
        for other in path.parent.glob("*/design.json"):
            combo = _read_json(other, None) or {}
            if combo.get("template") == "combo" and item_id in combo_ids(combo.get("config")):
                gone.add(other.parent.name)
        folder = _root(settings) / item_id
        # Something is left here only when deleting broke off halfway: this goes on from there.
        entry = _read_json(folder / "bin.json", None) or {"rules": [], "playlists": [], "items": []}
        playlists = [item for item in list_playlists(settings) if gone & set(item.get("design_ids", []))]
        showing = [
            {"id": device["id"], "assignment": device["assignment"], "item": _shown(device)}
            for device in list_devices(settings)
            if (device.get("assignment") or {}).get("type") == "playlist"
        ]
        entry.update(
            id=item_id,
            name=design.get("name", ""),
            type=design.get("template") or design.get("type"),
            deleted_at=datetime.now().astimezone().isoformat(),
            items=sorted(gone | set(entry["items"])),
            rules=entry["rules"] + [rule for rule in list_rules(settings) if rule.get("design_id") in gone],
            playlists=entry["playlists"]
            + [
                {
                    "playlist": item,
                    "emptied": gone >= set(item["design_ids"]),
                    "screens": [d for d in showing if d["assignment"].get("playlist_id") == item["id"]],
                }
                for item in playlists
            ],
        )
        _save(settings, entry)
        _take_out(settings, gone)
        # The item itself last: if something fails before this, deleting can be tried again.
        for value in sorted(gone, key=lambda value: value == item_id):
            _move(settings, value, path.parent / value, folder / "items" / value)
    empty_old(settings)


def _shown(device: dict) -> str | None:
    return (device.get("current_item") or {}).get("id")


def _take_out(settings: Settings, gone: set[str]) -> None:
    with file_lock(settings.data_dir / "rules.json"):
        rules = list_rules(settings)
        kept = [rule for rule in rules if rule.get("design_id") not in gone]
        if len(kept) != len(rules):
            _write(settings.data_dir / "rules.json", kept)
    emptied, changed = [], False
    with file_lock(settings.data_dir / "playlists.json"):
        playlists = list_playlists(settings)
        for item in playlists:
            ids = item.get("design_ids", [])
            left = [value for value in ids if value not in gone]
            if len(left) == len(ids):
                continue
            changed = True
            item["design_ids"] = left
            for value in gone:
                (item.get("item_settings") or {}).pop(value, None)
            if left:
                item["position"] = int(item.get("position", 0)) % len(left)
            else:
                emptied.append(item["id"])
        if changed:
            _write(settings.data_dir / "playlists.json", playlists)
    for playlist_id in emptied:
        delete_playlist(settings, playlist_id)


def restore_item(settings: Settings, item_id: str) -> dict:
    """Put an item back where it was, with what went along when it was deleted."""
    with _lock(settings):
        entry = _entry_or_404(settings, item_id)
        folder, designs = _root(settings) / item_id, settings.data_dir / "designs"
        _move(settings, item_id, folder / "items" / item_id, designs / item_id)
        back = {item_id}
        for value in entry["items"]:
            combo = _read_json(folder / "items" / value / "design.json", None)
            if value == item_id or combo is None:
                continue
            missing = [part for part in combo_ids(combo.get("config")) if not _known_design(settings, part)]
            if missing:  # its other half was deleted later: it comes back with that one
                _hand_over(settings, entry, value, missing[0])
            else:
                _move(settings, value, folder / "items" / value, designs / value)
                back.add(value)
        _put_rules_back(settings, entry, back)
        _put_playlists_back(settings, entry, back)
        shutil.rmtree(folder)
        return _read_design(designs / item_id)


def _hand_over(settings: Settings, entry: dict, combo_id: str, other_id: str) -> None:
    other = _entry(settings, other_id)
    if other is None:
        return
    source, target = (_root(settings) / key / "items" / combo_id for key in (entry["id"], other_id))
    _move(settings, combo_id, source, target)
    other["items"].append(combo_id)
    other["rules"] += [rule for rule in entry["rules"] if rule.get("design_id") == combo_id]
    other["playlists"] += [
        item for item in entry["playlists"] if combo_id in item["playlist"].get("design_ids", [])
    ]
    _save(settings, other)


def _put_rules_back(settings: Settings, entry: dict, back: set[str]) -> None:
    screens = {device["id"] for device in list_devices(settings)}
    with file_lock(settings.data_dir / "rules.json"):
        rules = list_rules(settings)
        there, before = {rule.get("id") for rule in rules}, len(rules)
        for rule in entry["rules"]:
            targets = [value for value in rule.get("target_device_ids", []) if value in screens]
            if rule.get("design_id") not in back or rule["id"] in there or not targets:
                continue
            # As if saved now, so a time that has just passed does not start it.
            saved = datetime.now().astimezone().isoformat()
            rules.append({**rule, "target_device_ids": targets, "updated_at": saved})
            there.add(rule["id"])
        if len(rules) != before:
            _write(settings.data_dir / "rules.json", rules)


def _put_playlists_back(settings: Settings, entry: dict, back: set[str]) -> None:
    recreated = []
    with file_lock(settings.data_dir / "playlists.json"):
        playlists = list_playlists(settings)
        for item in entry["playlists"]:
            was = item["playlist"]
            now = next((playlist for playlist in playlists if playlist["id"] == was["id"]), None)
            if now is None:
                if not item["emptied"]:
                    continue  # someone deleted the playlist itself since then
                ids = [value for value in was["design_ids"] if value in back]
                if not ids:
                    continue
                own = {k: v for k, v in (was.get("item_settings") or {}).items() if k in ids}
                now = {**was, "design_ids": ids, "item_settings": own, "position": 0}
                playlists.append(now)
                recreated.append(item)
                continue
            for index, value in enumerate(was["design_ids"]):
                if value not in back or value in now["design_ids"] or len(now["design_ids"]) >= 100:
                    continue
                index = min(index, len(now["design_ids"]))
                now["design_ids"].insert(index, value)
                if index <= int(now.get("position", 0)):  # what is on now stays on
                    now["position"] = int(now.get("position", 0)) + 1
                if value in (was.get("item_settings") or {}):
                    now["item_settings"] = {
                        **(now.get("item_settings") or {}),
                        value: was["item_settings"][value],
                    }
        _write(settings.data_dir / "playlists.json", playlists)
    if recreated:
        _play_again(settings, recreated)


def _play_again(settings: Settings, recreated: list[dict]) -> None:
    """Screens that played a playlist which came back play it again, unless they show something else by now."""
    shown = {device["id"]: _shown(device) for device in list_devices(settings)}
    path = settings.data_dir / "devices.json"
    with file_lock(path):
        inventory = _read_json(path, [])
        for screen in (screen for item in recreated for screen in item["screens"]):
            for device in inventory:
                free = device["id"] == screen["id"] and not device.get("assignment")
                if free and shown.get(device["id"]) == screen["item"]:
                    device["assignment"] = screen["assignment"]
        _write(path, inventory)


# ---------- Undo, right after deleting a playlist or a rule ----------
UNDO_FOR = timedelta(hours=1)
_UNDO_MOST = 20


def _undo_file(settings: Settings) -> Path:
    return settings.data_dir / "undo.json"


def _still_there(settings: Settings) -> list[dict]:
    rows, now = _read_json(_undo_file(settings), []), datetime.now().astimezone()
    return [r for r in rows if now - datetime.fromisoformat(r["deleted_at"]) < UNDO_FOR][-_UNDO_MOST:]


def _delete(settings: Settings, kind: str, id_: str, delete, **more) -> None:
    rows = list_playlists(settings) if kind == "playlists" else list_rules(settings)
    index = next((i for i, row in enumerate(rows) if row.get("id") == id_), None)
    delete(settings, id_)
    if index is None:
        return
    at = datetime.now().astimezone().isoformat()
    with file_lock(_undo_file(settings)):
        kept = [r for r in _still_there(settings) if r["row"]["id"] != id_]
        write_json(
            _undo_file(settings),
            [*kept, {"kind": kind, "row": rows[index], "index": index, "deleted_at": at, **more}],
        )


def delete_playlist_alone(settings: Settings, playlist_id: str) -> None:
    screens = [
        {"id": device["id"], "assignment": device["assignment"], "item": _shown(device)}
        for device in list_devices(settings)
        if (device.get("assignment") or {}).get("playlist_id") == playlist_id
    ]
    _delete(settings, "playlists", playlist_id, delete_playlist, screens=screens)


def delete_rule_alone(settings: Settings, rule_id: str) -> None:
    _delete(settings, "rules", rule_id, delete_rule)


def undo(settings: Settings, kind: str, id_: str) -> dict:
    """Put a playlist or rule back in its place, without the items and screens that are gone by now."""
    with file_lock(_undo_file(settings)):
        rows = _still_there(settings)
        found = next((r for r in rows if (r["kind"], r["row"]["id"]) == (kind, id_)), None)
        if found is None:
            raise HTTPException(404, "This can no longer be undone")
        inventory = {device["id"] for device in list_devices(settings)}
        screens = [d for d in found["row"].get("target_device_ids", []) if d in inventory]
        back = {
            **found["row"],
            "target_device_ids": screens,
            # As if saved now, so a time that has just passed does not start it.
            "updated_at": datetime.now().astimezone().isoformat(),
        }
        if kind == "playlists":
            back["design_ids"] = ids = [i for i in back["design_ids"] if _known_design(settings, i)]
            own = back.get("item_settings") or {}
            back["item_settings"] = {key: value for key, value in own.items() if key in ids}
            back["position"] = 0
            if not ids:
                raise HTTPException(409, "The items of this playlist are gone")
        elif not _known_design(settings, back["design_id"]):
            raise HTTPException(409, "The item of this rule is gone")
        else:
            back["enabled"] = back["enabled"] and bool(screens)
        path = settings.data_dir / f"{kind}.json"
        with file_lock(path):
            there = _read_json(path, [])
            if all(row["id"] != id_ for row in there):
                there.insert(min(found["index"], len(there)), back)
                _write(path, there)
        if kind == "playlists":
            _play_again(settings, [found])
        write_json(_undo_file(settings), [r for r in rows if r is not found])
    return back


def bin_items(settings: Settings) -> list[dict]:
    """What is in the bin, the last deleted first."""
    empty_old(settings)
    found = []
    for folder in _folders(settings):
        entry = _entry(settings, folder.name)
        if entry is None:
            continue
        gone = datetime.fromisoformat(entry["deleted_at"]) + timedelta(days=DAYS)
        found.append(
            {
                "id": entry["id"],
                "name": entry["name"],
                "type": entry["type"],
                "deleted_at": entry["deleted_at"],
                "days_left": max(1, (gone - datetime.now().astimezone()).days + 1),
            }
        )
    return sorted(found, key=lambda item: item["deleted_at"], reverse=True)


def picture(settings: Settings, item_id: str) -> Path:
    _entry_or_404(settings, item_id)
    folder = _root(settings) / item_id / "items" / item_id
    for name in ("preview.png", "source.png"):
        if (folder / name).is_file():
            return folder / name
    raise HTTPException(404, "There is no picture of this item")


def delete_for_good(settings: Settings, item_id: str) -> None:
    with _lock(settings):
        _entry_or_404(settings, item_id)
        shutil.rmtree(_root(settings) / item_id)


def empty_bin(settings: Settings) -> None:
    with _lock(settings):
        for folder in _folders(settings):
            if _entry(settings, folder.name):
                shutil.rmtree(folder)


def empty_old(settings: Settings, now: datetime | None = None) -> None:
    """What was deleted more than thirty days ago is gone for good."""
    now = now or datetime.now().astimezone()
    with _lock(settings):
        for folder in _folders(settings):
            entry = _entry(settings, folder.name)
            if entry is None:
                continue
            try:
                old = now - datetime.fromisoformat(entry["deleted_at"]) >= timedelta(days=DAYS)
            except (KeyError, TypeError, ValueError):
                _LOGGER.warning("No date for %s in the bin", folder.name)
                continue
            if old:
                shutil.rmtree(folder, ignore_errors=True)


def _folders(settings: Settings) -> list[Path]:
    root = _root(settings)
    return [path for path in root.iterdir() if path.is_dir()] if root.is_dir() else []
