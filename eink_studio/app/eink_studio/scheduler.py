from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta

from fastapi import HTTPException

from .config import Settings
from .schedule import (
    _write as _write_schedule,
    list_playlists,
    list_rules,
)
from .devices import (
    display_item,
    clear_display,
    get_device,
    list_devices as get_devices,
    set_assignment,
)

from eink_studio import ha_client
from eink_studio.albums import refresh_albums
from eink_studio.refresh import _refresh_dynamic_designs
from eink_studio.storage import _read_json

_LOGGER = logging.getLogger(__name__)


def _in_quiet_window(now: datetime, start: str | None, end: str | None) -> bool:
    if not start or not end or start == end:
        return False
    current_time = now.timetz().replace(tzinfo=None)
    start_time = time.fromisoformat(start)
    end_time = time.fromisoformat(end)
    return (
        (start_time <= current_time < end_time)
        if start_time < end_time
        else (current_time >= start_time or current_time < end_time)
    )


async def _schedule_tick(settings: Settings) -> None:
    """Advance each assigned playlist and apply/restore targeted rule overrides."""
    now = datetime.now().astimezone()
    await _refresh_dynamic_designs(settings, now)
    await refresh_albums(settings, now)
    rules = list_rules(settings)
    # Fetch remote states before reading runtime files. All mutations below run in one event-loop turn.
    states = {}
    for rule in rules:
        trigger = rule.get("trigger", {})
        entity = trigger.get("entity_id")
        if trigger.get("type") == "state" and entity and entity not in states:
            states[entity] = await ha_client._ha_entity_state(settings, entity)
    playlists = {item.get("id"): item for item in list_playlists(settings)}
    playback_file = settings.data_dir / "playback.json"
    playback = _read_json(playback_file, {})
    if not isinstance(playback, dict):
        playback = {}
    runtime_path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(runtime_path, {})
    if not isinstance(runtime, dict):
        runtime = {}
    changed = False

    # Expire temporary overrides and restore each screen's previous assignment.
    for device in get_devices(settings):
        state = runtime.get("overrides", {}).get(device["id"])
        if not state:
            continue
        expires = state.get("expires_at")
        try:
            expired = expires is not None and now >= datetime.fromisoformat(expires)
        except (TypeError, ValueError):
            expired = True
        if expires is None and state.get("until_change"):
            source_rule = next(
                (item for item in list_rules(settings) if item.get("id") == state.get("rule_id")), None
            )
            trigger = source_rule.get("trigger", {}) if source_rule else {}
            if trigger.get("type") == "state":
                observed = states.get(trigger["entity_id"])
                expired = observed is not None and observed != trigger["to_state"]
        if expired:
            prior = state.get("assignment")
            if prior and prior.get("type") == "item":
                design = _read_json(
                    settings.data_dir / "designs" / prior.get("item_id", "") / "design.json", None
                )
                if design:
                    display_item(
                        settings,
                        device["id"],
                        design,
                        assignment=prior,
                        slice_info=prior.get("slice"),
                        via={"rule_ended": True},
                    )
                else:
                    set_assignment(settings, device["id"], None)
            else:
                set_assignment(settings, device["id"], prior)
                if prior is None:
                    clear_display(settings, device["id"])
                if prior and prior.get("playlist_id") in playlists:
                    pl = playlists[prior["playlist_id"]]
                    ids = pl.get("design_ids", [])
                    if ids:
                        record = playback.get("screens", {}).get(device["id"], {})
                        index = int(record.get("index", 0)) % len(ids)
                        design = _read_json(settings.data_dir / "designs" / ids[index] / "design.json", None)
                        if design:
                            display_item(settings, device["id"], design, via={"rule_ended": True})
            runtime["overrides"].pop(device["id"], None)
            changed = True

    # Each playlist advances independently; all assigned screens see that same item.
    inventory = get_devices(settings)
    for playlist in playlists.values():
        if not playlist.get("enabled") or not playlist.get("design_ids"):
            continue
        assigned = [
            device
            for device in inventory
            if (device.get("assignment") or {}).get("type") == "playlist"
            and (device.get("assignment") or {}).get("playlist_id") == playlist["id"]
            and not device.get("paused")
            and device["id"] not in runtime.get("overrides", {})
        ]
        targets = set(playlist.get("target_device_ids") or [device["id"] for device in assigned])

        def screen_is_quiet(device: dict) -> bool:
            quiet = (device.get("applied_settings") or device["settings"])["quiet"]
            return _in_quiet_window(
                now, quiet["from"] or playlist.get("quiet_start"), quiet["to"] or playlist.get("quiet_end")
            )

        assigned = [device for device in assigned if device["id"] in targets and not screen_is_quiet(device)]
        if not assigned:
            continue
        for device in assigned:
            key = device["id"]
            record = playback.get("screens", {}).get(key, {})
            if record.get("playlist_id") != playlist["id"]:
                record = playback.get(playlist["id"], {})
            try:
                due = datetime.fromisoformat(record["last_at"]) + timedelta(
                    seconds=playlist["interval_seconds"]
                )
            except (KeyError, ValueError, TypeError):
                due = now
            if now < due:
                continue
            index = (int(record.get("index", -1)) + 1) % len(playlist["design_ids"])
            design = _read_json(
                settings.data_dir / "designs" / playlist["design_ids"][index] / "design.json", None
            )
            if design:
                display_item(
                    settings, key, design, assignment={"type": "playlist", "playlist_id": playlist["id"]}
                )
                playback.setdefault("screens", {})[key] = {
                    "playlist_id": playlist["id"],
                    "index": index,
                    "last_at": now.isoformat(),
                }
                changed = True

    def apply_override(rule: dict) -> None:
        design = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None)
        if not design:
            return
        expires_at = (
            None
            if rule.get("duration") == "until_change"
            else (now + timedelta(seconds=int(rule.get("duration", 600)))).isoformat()
        )
        overrides = runtime.setdefault("overrides", {})
        for device_id in rule.get("target_device_ids", ["simulator"]):
            try:
                device = get_device(settings, device_id)
            except HTTPException:
                continue
            previous = overrides.get(device_id, {}).get("assignment", device.get("assignment"))
            display_item(
                settings,
                device_id,
                design,
                assignment={"type": "item", "item_id": design["id"], "rule_id": rule["id"]},
            )
            overrides[device_id] = {
                "assignment": previous,
                "expires_at": expires_at,
                "rule_id": rule["id"],
                "until_change": expires_at is None,
            }
        runtime.setdefault("rules", {})[rule["id"]] = {"fired": now.isoformat()}

    for rule in rules:
        if not rule.get("enabled"):
            continue
        trigger = rule["trigger"]
        fire_key = None
        if trigger["type"] == "time":
            fire_key = f"{now.date().isoformat()} {trigger['at']}"
            previous = runtime.get("rules", {}).get(rule["id"], {}).get("fired")
            should_fire = now.strftime("%H:%M") == trigger["at"] and previous != fire_key
        else:
            observed = states.get(trigger["entity_id"])
            previous = runtime.setdefault("rules", {}).get(rule["id"], {}).get("state")
            should_fire = observed == trigger["to_state"] and previous != observed
            runtime["rules"].setdefault(rule["id"], {})["state"] = observed
            changed = True
        targets = rule.get("target_device_ids", ["simulator"])
        if (
            should_fire
            and not _in_quiet_window(now, rule.get("quiet_start"), rule.get("quiet_end"))
            and targets
        ):
            apply_override(rule)
            if fire_key:
                runtime["rules"][rule["id"]]["fired"] = fire_key
            changed = True
    if changed:
        _write_schedule(playback_file, playback)
        _write_schedule(runtime_path, runtime)


async def _test_rule(settings: Settings, rule: dict) -> None:
    """Run a saved rule immediately using the same temporary override path."""
    now = datetime.now().astimezone()
    runtime_path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(runtime_path, {})
    if not isinstance(runtime, dict):
        runtime = {}
    design = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None)
    if not design:
        raise HTTPException(404, "Rule item not found")
    overrides = runtime.setdefault("overrides", {})
    for device_id in rule.get("target_device_ids", ["simulator"]):
        device = get_device(settings, device_id)
        previous = overrides.get(device_id, {}).get("assignment", device.get("assignment"))
        display_item(
            settings,
            device_id,
            design,
            assignment={"type": "item", "item_id": design["id"], "rule_id": rule["id"]},
        )
        duration = rule.get("duration", 600)
        expires = None if duration == "until_change" else (now + timedelta(seconds=int(duration))).isoformat()
        overrides[device_id] = {
            "assignment": previous,
            "expires_at": expires,
            "rule_id": rule["id"],
            "until_change": expires is None,
        }
    _write_schedule(runtime_path, runtime)


def _sync_playlist_devices(settings: Settings, playlist: dict) -> None:
    """Keep screen assignments and the playlist target list in sync."""
    targets = set(playlist.get("target_device_ids", []))
    for device in get_devices(settings):
        assignment = device.get("assignment") or {}
        if (
            assignment.get("type") == "playlist"
            and assignment.get("playlist_id") == playlist["id"]
            and device["id"] not in targets
        ):
            set_assignment(settings, device["id"], None)
        elif device["id"] in targets:
            set_assignment(settings, device["id"], {"type": "playlist", "playlist_id": playlist["id"]})


def _detach_devices_from_playlists(
    settings: Settings, device_ids: list[str], keep_playlist: str | None = None
) -> list[dict]:
    """Remove moved screens from stale playlist target lists."""
    selected = set(device_ids)
    playlists = list_playlists(settings)
    changed = False
    for playlist in playlists:
        if playlist.get("id") == keep_playlist:
            continue
        targets = playlist.get("target_device_ids", [])
        updated = [device_id for device_id in targets if device_id not in selected]
        if updated != targets:
            playlist["target_device_ids"] = updated
            changed = True
    if changed:
        _write_schedule(settings.data_dir / "playlists.json", playlists)
    return playlists


async def _run_scheduler(settings: Settings) -> None:
    while True:
        try:
            await _schedule_tick(settings)
        except Exception:  # noqa: BLE001 - keep the service alive after one bad rule
            _LOGGER.exception("PicPak playback scheduler could not complete this cycle")
        await asyncio.sleep(15)
