"""What the Insights page shows: the totals of insights.py with the names of what is in the app now, and tips."""

from __future__ import annotations

from datetime import datetime, timedelta

from . import insights
from .config import Settings
from .devices import list_devices
from .panels import combo_ids
from .schedule import list_playlists, list_rules
from .storage import _read_json
from .wifi_frames import is_wifi_frame

PERIODS = (7, 30, 90)
UNUSED_AFTER = timedelta(days=60)
RULE_IDLE_AFTER = timedelta(days=14)
# A tip needs enough to go on.
TIP_DAYS = 7
TIP_REFRESHES = 50


def _designs(settings: Settings) -> dict[str, dict]:
    rows = (_read_json(path, None) for path in (settings.data_dir / "designs").glob("*/design.json"))
    return {row["id"]: row for row in rows if isinstance(row, dict) and row.get("id")}


def _ids_of(settings: Settings) -> tuple[dict, list, list]:
    designs, playlists, rules = _designs(settings), list_playlists(settings), list_rules(settings)
    return designs, playlists, rules


def _read(settings: Settings, days: int, designs: dict, rules: list) -> dict:
    return insights.read(settings, days, {"items": list(designs), "rules": [rule["id"] for rule in rules]})


def _parts(designs: dict) -> dict[str, list[str]]:
    """Per combination the items in it: they are seen without being on a screen themselves."""
    return {
        key: combo_ids(row.get("config")) for key, row in designs.items() if row.get("template") == "combo"
    }


def _uses(key: str, total: dict) -> dict:
    """On how many screens, how often and how long an item was shown."""
    on = {
        device_id: screen["items"][key]
        for device_id, screen in total.get("screens", {}).items()
        if key in screen.get("items", {})
    }
    return {
        "shown": sum(row.get("shown", 0) for row in on.values()),
        "seconds": sum(row.get("seconds", 0) for row in on.values()),
        "screens": sorted(on, key=lambda device_id: -on[device_id].get("seconds", 0)),
    }


def item_line(settings: Settings, item_id: str) -> dict:
    """One item over everything that is kept."""
    designs, playlists, rules = _ids_of(settings)
    found = _read(settings, insights.KEEP_DAYS, designs, rules)
    last = found["state"].get("last", {}).get("items", {}).get(item_id)
    counted = found["total"].get("items", {}).get(item_id, {})
    return {
        "since": found["state"]["since"],
        **_uses(item_id, found["total"]),
        "last_at": last[0] if last else None,
        "last_screen": last[1] if last else None,
        "edits": counted.get("edits", 0),
        "playlists": sum(item_id in row.get("design_ids", []) for row in playlists),
        "rules": sum(row.get("design_id") == item_id for row in rules),
        "combinations": sum(item_id in ids for ids in _parts(designs).values()),
    }


def report(settings: Settings, days: int) -> dict:
    devices = list_devices(settings)
    designs, playlists, rules = _ids_of(settings)
    found = _read(settings, days, designs, rules)
    total, state, now = found["total"], found["state"], found["now"]
    last, first, parts = state.get("last", {}), state["first"], _parts(designs)
    counted = {
        kind: total.get(kind, {}) for kind in ("screens", "items", "playlists", "rules", "sources", "albums")
    }

    items = []
    for key, design in designs.items():
        own = counted["items"].get(key, {})
        when = last.get("items", {}).get(key)
        items.append(
            {
                "id": key,
                "name": design.get("name"),
                **_uses(key, total),
                "edits": own.get("edits", 0),
                "updates": own.get("updates", 0),
                "failed": own.get("failed", 0),
                "last_at": when[0] if when else None,
                "combinations": sum(key in ids for ids in parts.values()),
            }
        )
    items.sort(key=lambda row: (-row["seconds"], -row["shown"], str(row["name"]).lower()))
    seen = {row["id"] for row in items if row["seconds"] or row["shown"]}
    seen |= {part for key in seen & set(parts) for part in parts[key] if part in designs}

    playlist_rows = []
    for row in playlists:
        own = counted["playlists"].get(row["id"], {})
        got = [
            {
                "id": key,
                **{
                    name: own.get("items", {}).get(key, {}).get(name, 0)
                    for name in ("shown", "seconds", "skipped")
                },
            }
            for key in row.get("design_ids", [])
        ]
        playlist_rows.append(
            {
                "id": row["id"],
                "name": row["name"],
                "turns": sum(item["shown"] for item in got),
                "skipped": sum(item["skipped"] for item in got),
                "edits": own.get("edits", 0),
                "items": got,
            }
        )
    rule_rows = [
        {
            "id": row["id"],
            "name": row["name"],
            "enabled": bool(row.get("enabled")),
            "runs": counted["rules"].get(row["id"], {}).get("runs", 0),
            "last_at": (last.get("rules", {}).get(row["id"]) or [None])[0],
        }
        for row in rules
    ]
    screen_rows = []
    for row in devices:
        own = counted["screens"].get(row["id"], {})
        on = {key: value.get("seconds", 0) for key, value in own.get("items", {}).items() if key in designs}
        screen_rows.append(
            {
                "id": row["id"],
                "name": row["name"],
                "real": bool(row.get("ble_address")) or is_wifi_frame(row),
                **{key: own.get(key, 0) for key in ("refreshes", "checkins", "missed", "presses", "battery")},
                "buttons": own.get("buttons", {}),
                "measured": row.get("battery_percent") is not None,
                "most": max(on, key=on.get) if on else None,
                "playlists": own.get("playlists", {}),
            }
        )
    source_rows = [
        {
            "id": key,
            "ok": row.get("ok", 0),
            "failed": row.get("failed", 0),
            "failed_at": (last.get("failures", {}).get(key) or [None])[0],
        }
        for key, row in sorted(counted["sources"].items())
    ]
    album_rows = []
    for key, design in designs.items():
        if isinstance(design.get("album"), dict):
            photos = counted["albums"].get(key, {}).get("photos", {})
            most = max(photos.values(), default=0)
            count = design["album"].get("count") or 0
            album_rows.append(
                {"id": key, "name": design.get("name"), "photos": count, "shown": len(photos), "most": most}
            )

    # Only frames that call by themselves can be late.
    calls = [row for row in screen_rows if row["real"]]
    checkins, missed = (sum(row[key] for row in calls) for key in ("checkins", "missed"))
    edits = {
        kind: [own["edits"] for own in counted[kind].values() if own.get("edits")]
        for kind in ("items", "playlists", "rules", "screens")
    }
    return {
        "days": days,
        "since": state["since"],
        "totals": {
            "refreshes": sum(total.get("causes", {}).values()),
            "before": found["before"],
            "causes": {cause: total.get("causes", {}).get(cause, 0) for cause in insights.CAUSES},
            "items": len(designs),
            "items_shown": len(seen),
            "checkins": checkins,
            "missed": missed,
            "edits": sum(sum(rows) for rows in edits.values()),
            "edited": {kind: len(rows) for kind, rows in edits.items()},
        },
        "per_day": found["per_day"],
        "items": items,
        "playlists": playlist_rows,
        "rules": rule_rows,
        "screens": screen_rows,
        "sources": source_rows,
        "albums": album_rows,
        "tips": _tips(
            now, state, first, days, devices, designs, playlists, rules, parts, screen_rows, source_rows
        ),
    }


def _tips(now, state, first, days, devices, designs, playlists, rules, parts, screens, sources) -> list[dict]:
    """What is worth a look. Nothing is changed or removed by itself."""

    def older(iso: str | None, than: timedelta) -> bool:
        return bool(iso) and now - datetime.fromisoformat(iso) >= than

    tips, last = [], state.get("last", {})
    if older(state["since"], timedelta(days=TIP_DAYS)):
        checkin = {row["id"]: row["settings"]["checkin_minutes"] for row in devices}
        for screen in screens:
            if not screen["real"]:
                continue
            for playlist in playlists:
                share = screen["playlists"].get(playlist["id"], 0) / max(screen["refreshes"], 1)
                every = playlist["interval_seconds"]
                # Slower turns only help when the frame now shows every one of them.
                if (
                    screen["refreshes"] >= TIP_REFRESHES
                    and share > 0.5
                    and checkin[screen["id"]] * 60 <= every < 7200
                    and not any(
                        (own or {}).get("seconds") for own in playlist.get("item_settings", {}).values()
                    )
                ):
                    tips.append(
                        {
                            "kind": "battery",
                            "screen": screen["id"],
                            "playlist": playlist["id"],
                            "share": round(share * 100),
                            "minutes": every // 60,
                        }
                    )
            calls = screen["checkins"] + screen["missed"]
            if calls >= TIP_REFRESHES and screen["missed"] / calls > 0.1:
                tips.append(
                    {"kind": "missed", "screen": screen["id"], "missed": screen["missed"], "of": calls}
                )
        for source in sources:
            tries = source["ok"] + source["failed"]
            if source["failed"] >= 10 and source["failed"] / tries >= 0.05:
                tips.append(
                    {"kind": "source", "source": source["id"], "failed": source["failed"], "of": tries}
                )
    inside = {part for ids in parts.values() for part in ids}
    on_now = {(row.get("current_item") or {}).get("id") for row in devices}
    unused = [
        key
        for key in designs
        if key not in inside
        and key not in on_now
        and older(first["items"].get(key), UNUSED_AFTER)
        and older((last.get("items", {}).get(key) or [first["items"][key]])[0], UNUSED_AFTER)
    ]
    if unused:
        unused.sort(key=lambda key: str(designs[key].get("name")).lower())
        tips.append({"kind": "unused", "items": unused, "days": UNUSED_AFTER.days})
    for rule in rules:
        if (
            rule.get("enabled")
            and rule["id"] not in last.get("rules", {})
            and older(first["rules"].get(rule["id"]), RULE_IDLE_AFTER)
        ):
            tips.append({"kind": "rule", "rule": rule["id"], "since": first["rules"][rule["id"]]})
    return tips
