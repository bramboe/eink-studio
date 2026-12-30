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
    trigger_entities,
)
from .devices import (
    display_item,
    clear_display,
    get_device,
    get_device_state,
    list_devices as get_devices,
    set_assignment,
)

from eink_studio import ha_client, insights, playlist_turns, vault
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


# Home Assistant says this of an entity it cannot reach. Shortly after a restart that is no news about a lamp;
# a lamp that stays away, such as one behind a wall switch, no longer counts.
_NO_STATE = (None, "unavailable", "unknown")
_GONE_AFTER = timedelta(minutes=5)


def _holds(trigger: dict, states: dict, missing: dict, now: datetime) -> bool | None:
    """Is what a rule waits for so now? None: that cannot be told, so it stays as it was."""
    wanted, unsure, known = trigger["to_state"], False, []
    for entity in trigger_entities(trigger):
        observed = states.get(entity)
        if observed != wanted and observed in _NO_STATE:
            since = missing.get(entity)
            unsure = unsure or not since or now - datetime.fromisoformat(since) < _GONE_AFTER
        else:
            known.append(observed == wanted)
    if trigger.get("match") == "all":
        if False in known:
            return False
        return True if known and not unsure else None
    if True in known:
        return True
    return False if known and not unsure else None


async def _schedule_tick(settings: Settings) -> None:
    """Advance each assigned playlist and apply/restore targeted rule overrides."""
    now = datetime.now().astimezone()
    # A network folder can be slow or hang; the screens then go on with the copy.
    vault.sync_in_background(settings.data_dir, now)
    await _refresh_dynamic_designs(settings, now)
    await refresh_albums(settings, now)
    rules = list_rules(settings)
    # Fetch remote states before reading runtime files. All mutations below run in one event-loop turn.
    states = {}
    for rule in rules:
        for entity in trigger_entities(rule["trigger"]):
            if entity not in states:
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

    missing = {
        entity: runtime.get("missing", {}).get(entity) or now.isoformat()
        for entity, observed in states.items()
        if observed in _NO_STATE
    }
    if missing != runtime.get("missing", {}):
        runtime["missing"] = missing
        changed = True

    # Which rules on a Home Assistant state apply now: switched on, within their hours and with that state.
    begun, applies = set(), {}
    for rule in rules:
        if rule["trigger"]["type"] != "state":
            continue
        kept = runtime.setdefault("rules", {}).setdefault(rule["id"], {})
        holds = _holds(rule["trigger"], states, missing, now)
        if holds is None:
            holds = bool(kept.get("held"))
        active = (
            holds
            and rule.get("enabled")
            and not _in_quiet_window(now, rule.get("quiet_start"), rule.get("quiet_end"))
        )
        applies[rule["id"]] = active = bool(active)
        if active and not kept.get("active"):
            begun.add(rule["id"])
        if (kept.get("held"), kept.get("active")) != (holds, active):
            kept.update(held=holds, active=active)
            changed = True
    freed = set()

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
            # An item put on by hand stays until someone takes it off.
            expired = state.get("rule_id") != "manual" and not applies.get(state.get("rule_id"))
        if expired:
            freed.add(device["id"])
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
                        index = playlist_turns.current_index(pl, record, None) or 0
                        design = _read_json(settings.data_dir / "designs" / ids[index] / "design.json", None)
                        if design:
                            display_item(settings, device["id"], design, via={"rule_ended": True})
            runtime["overrides"].pop(device["id"], None)
            changed = True

    def read_design(design_id: str) -> dict | None:
        return _read_json(settings.data_dir / "designs" / design_id / "design.json", None)

    # Each screen has its own place in its playlist.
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
            shown = (get_device_state(settings, key).get("current_item") or {}).get("id")
            following = playlist_turns.turn(playlist, read_design, record, shown, now)
            if following is None:
                continue
            if following["item"] != shown or not record.get("last_at"):
                display_item(
                    settings,
                    key,
                    read_design(following["item"]),
                    assignment={"type": "playlist", "playlist_id": playlist["id"]},
                )
            playback.setdefault("screens", {})[key] = following
            changed = True

    def apply_override(rule: dict, targets: list[str]) -> None:
        design = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None)
        if not design:
            return
        expires_at = (
            None
            if rule.get("duration") == "until_change"
            else (now + timedelta(seconds=int(rule.get("duration", 600)))).isoformat()
        )
        overrides = runtime.setdefault("overrides", {})
        for device_id in targets:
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
        runtime.setdefault("rules", {}).setdefault(rule["id"], {})["fired"] = now.isoformat()

    for rule in rules:
        if not rule.get("enabled"):
            continue
        trigger = rule["trigger"]
        fire_key = None
        targets = rule.get("target_device_ids", ["simulator"])
        if trigger["type"] == "time":
            fire_key = f"{now.date().isoformat()} {trigger['at']}"
            previous = runtime.get("rules", {}).get(rule["id"], {}).get("fired")
            should_fire = (
                now.strftime("%H:%M") == trigger["at"]
                and previous != fire_key
                and not _in_quiet_window(now, rule.get("quiet_start"), rule.get("quiet_end"))
            )
        elif rule["id"] in begun:
            should_fire = True
        else:
            # Another rule was on this screen for a while; this one still applies, so it comes back.
            targets = [device_id for device_id in targets if device_id in freed]
            should_fire = rule.get("duration") == "until_change" and applies[rule["id"]]
        if should_fire and targets:
            apply_override(rule, targets)
            if fire_key or rule["id"] in begun:  # not when it comes back after another rule
                insights.rule_ran(settings, rule["id"])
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
