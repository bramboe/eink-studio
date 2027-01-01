from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import datetime, timedelta

from fastapi import HTTPException

from .config import Settings
from .schedule import (
    _write as _write_schedule,
    in_hours as _in_quiet_window,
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

from eink_studio import ha_client, insights, item_bin, on_panel, playlist_turns, together, vault, wifi_frames
from eink_studio.albums import refresh_albums
from eink_studio.refresh import DATED, _refresh_dynamic_designs
from eink_studio.storage import _read_json

_LOGGER = logging.getLogger(__name__)


# Home Assistant says this of an entity it cannot reach. Shortly after a restart that is no news about a lamp;
# a lamp that stays away, such as one behind a wall switch, no longer counts.
_NO_STATE = (None, "unavailable", "unknown")
_GONE_AFTER = timedelta(minutes=5)


def _meets(trigger: dict, observed: str | None) -> bool | None:
    """Is this state of an entity the one the rule waits for? None: the entity has none now, or no number."""
    if "to_state" in trigger:
        return True if observed == trigger["to_state"] else None if observed in _NO_STATE else False
    if observed in _NO_STATE:
        return None
    try:
        value = float(observed)
    except ValueError:
        return False
    if not math.isfinite(value):
        return False
    return value > trigger["above"] if "above" in trigger else value < trigger["below"]


def _holds(trigger: dict, states: dict, missing: dict, now: datetime) -> bool | None:
    """Is what a rule waits for so now? None: that cannot be told, so it stays as it was."""
    unsure, known = False, []
    for entity in trigger_entities(trigger):
        met = _meets(trigger, states.get(entity))
        if met is None:
            since = missing.get(entity)
            unsure = unsure or not since or now - datetime.fromisoformat(since) < _GONE_AFTER
        else:
            known.append(met)
    if trigger.get("match") == "all":
        if False in known:
            return False
        return True if known and not unsure else None
    if True in known:
        return True
    return False if known and not unsure else None


# How long after its time a rule still runs, at least: the app was just updating, or a source answered slowly.
_LATE = timedelta(minutes=10)
# A frame may come a little later than it was told to.
_GRACE = timedelta(minutes=10)


def _days_of(rule: dict) -> list[int]:
    return rule["trigger"].get("days") or list(range(7))


def _due_since(rule: dict, now: datetime) -> datetime | None:
    """When the time of this rule came, while it is not too late to run it. None: not now."""
    hour, minute = map(int, rule["trigger"]["at"].split(":"))
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due > now:
        due -= timedelta(days=1)
    if due.weekday() not in _days_of(rule):
        return None
    late = now - due
    if late < timedelta(minutes=1):
        return due
    if late >= max(_LATE, timedelta(seconds=int(rule.get("duration", 600)))):
        return None
    try:  # saved after its time: it begins tomorrow
        return due if datetime.fromisoformat(rule["updated_at"]) <= due else None
    except (KeyError, TypeError, ValueError):
        return None


def _put_on_for_a_while(settings: Settings, runtime: dict, rule: dict, targets: list[str], now) -> bool:
    """Show the item of a rule and remember what the screens go back to. False: the item is gone."""
    design = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None)
    if not design:
        return False
    duration = rule.get("duration", 600)
    seconds = None if duration == "until_change" else int(duration)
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
            "expires_at": (now + timedelta(seconds=seconds)).isoformat() if seconds else None,
            "rule_id": rule["id"],
            "until_change": seconds is None,
        }
        if seconds and wifi_frames.is_wifi_frame(device):
            # The frame is asleep. Its time starts when the frame shows it, if that is at its next visit.
            visit = timedelta(minutes=device["settings"]["checkin_minutes"]) * wifi_frames.STRETCH
            overrides[device_id].update(seconds=seconds, waits_until=(now + visit + _GRACE).isoformat())
    return True


def frame_has(settings: Settings, device_id: str, shown: str | None) -> None:
    """A frame fetched this state of its screen: something temporary on it starts to count now."""
    path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(path, {})
    state = (runtime.get("overrides") or {}).get(device_id) if isinstance(runtime, dict) else None
    if not state or not state.get("waits_until"):
        return
    if shown is None or shown != get_device_state(settings, device_id).get("updated_at"):
        return
    del state["waits_until"]
    now = datetime.now().astimezone()
    state["expires_at"] = (now + timedelta(seconds=state.pop("seconds"))).isoformat()
    _write_schedule(path, runtime)


def _may_change_by_itself(settings: Settings, design_id: str | None) -> bool:
    """The picture of this item can change at a moment the app does not know in advance."""
    design = _read_json(settings.data_dir / "designs" / (design_id or "") / "design.json", None) or {}
    live = (design.get("source_refresh") or {}).get("enabled") or design.get("album")
    return bool(live) or design.get("template") == "combo"


def changes_by_itself(design: dict) -> bool:
    """The picture of this item may be another one later today or tomorrow, so it cannot be handed out in advance."""
    live = (design.get("source_refresh") or {}).get("enabled") or design.get("album")
    return bool(live) or design.get("template") == "combo" or design.get("template") in DATED


def _from_rules(settings: Settings, device_id: str, now: datetime) -> tuple[list[datetime], bool]:
    """The next moment of every rule with a time for this screen, and whether there are no other rules for it."""
    moments, sure = [], True
    for rule in list_rules(settings):
        if not rule.get("enabled") or device_id not in rule.get("target_device_ids", ["simulator"]):
            continue
        if rule["trigger"]["type"] != "time":
            sure = False  # a lamp or a door does not say when
            continue
        hour, minute = map(int, rule["trigger"]["at"].split(":"))
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        at += timedelta(days=at <= now)
        while at.weekday() not in _days_of(rule):
            at += timedelta(days=1)
        if not _in_quiet_window(at, rule.get("quiet_start"), rule.get("quiet_end")):
            moments.append(at)
    return moments, sure


def _override(settings: Settings, device_id: str) -> dict | None:
    """Something that is on this screen for a while, in place of what belongs there."""
    runtime = _read_json(settings.data_dir / "rule-runtime.json", {})
    return (runtime.get("overrides") or {}).get(device_id)


def _playlist_on(settings: Settings, device: dict) -> tuple[dict, dict] | None:
    """The playlist that moves this screen on now, and its place in it: empty when it did not begin yet."""
    assignment = device.get("assignment") or {}
    playlist = next((p for p in list_playlists(settings) if p["id"] == assignment.get("playlist_id")), None)
    if not playlist or not playlist["enabled"] or not playlist["design_ids"]:
        return None
    if device.get("paused") or _override(settings, device["id"]):
        return None
    record = _read_json(settings.data_dir / "playback.json", {}).get("screens", {}).get(device["id"], {})
    return playlist, record if record.get("playlist_id") == playlist["id"] else {}


def _end_of(moment: datetime, start: str | None, end: str | None) -> datetime | None:
    """When the hours from `start` to `end` around this moment are over; None when it is not in them."""
    if not _in_quiet_window(moment, start, end):
        return None
    hour, minute = map(int, end.split(":"))
    after = moment.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return after + timedelta(days=after <= moment)


def _quiet_hours(device: dict, playlist: dict) -> tuple[str | None, str | None]:
    quiet = device["settings"]["quiet"]
    return quiet["from"] or playlist.get("quiet_start"), quiet["to"] or playlist.get("quiet_end")


# Looking ahead stops after this many turns, for a playlist that goes on every minute.
_LOOK_AHEAD = 2000


def _remembering(settings: Settings) -> Callable[[str], dict | None]:
    """Reads items, each only once: looking ahead asks for the same few all the time."""
    known: dict[str, dict | None] = {}

    def read(design_id: str) -> dict | None:
        if design_id not in known:
            known[design_id] = _read_json(settings.data_dir / "designs" / design_id / "design.json", None)
        return known[design_id]

    return read


def coming_turns(
    settings: Settings, device_id: str, now: datetime, limit: int
) -> tuple[list[tuple[datetime, dict]], datetime | None, int]:
    """What this screen shows next in its playlist: (moment, item) rows, for a frame that shows them by itself.

    Then the first change it cannot do by itself, None when there is none, and after how many seconds the rows may
    start again when that change never comes, because the frame cannot reach the app; 0: never."""
    device = get_device(settings, device_id)
    playing = _playlist_on(settings, device)
    if playing is None or not playing[1]:
        return [], None, 0
    playlist, record = playing
    shown = (get_device_state(settings, device_id).get("current_item") or {}).get("id")
    read = _remembering(settings)
    quiet, night = _quiet_hours(device, playlist), device["settings"].get("night")
    interval = timedelta(minutes=device["settings"]["checkin_minutes"])

    def rest(moment: datetime, item_id: str) -> datetime:
        """From when the panel may change again. It never does so more often than the frame checks in, unless the
        item itself has less time than that left: how often a panel is drawn is up to the battery too."""
        fast = playlist_turns.item_seconds(playlist, item_id) < interval.total_seconds()
        return moment + interval if fast else moment

    rules, _ = _from_rules(settings, device_id, now)
    ends = min(rules, default=None)
    line = playlist_turns.future(playlist, read, record, shown, now, lambda at: _end_of(at, *quiet))
    rows: list[tuple[datetime, dict]] = []
    last, ready, steps = shown, rest(now, shown) if shown in playlist["design_ids"] else now, 0
    coming = next(line, None)
    while coming is not None:
        moment = max(coming[0], ready)
        if night:
            moment = _end_of(moment, night["from"], night["to"]) or moment
        if ends and moment >= ends:
            return rows, ends, 0
        while coming is not None and coming[0] <= moment:
            item_id, coming, steps = coming[1], next(line, None), steps + 1
        if item_id == last:
            continue
        design = read(item_id)
        if design is None or changes_by_itself(design) or steps > _LOOK_AHEAD:
            return rows, moment, 0
        if len(rows) == limit:
            plain = not (night or rules or all(quiet))
            plain = plain and not any(o.get("when") for o in (playlist.get("item_settings") or {}).values())
            return rows, moment, int((moment - rows[0][0]).total_seconds()) if plain else 0
        rows.append((moment, design))
        last, ready = item_id, rest(moment, item_id)
    return rows, ends, 0


def _reached_by_itself(
    settings: Settings, device: dict, playlist: dict, record: dict, shown: str | None, now: datetime
) -> dict | None:
    """Where this screen is in its playlist when its frame went on by itself while the app was away, see ahead.py."""
    # The list of screens has only a summary.
    mine = get_device(settings, device["id"]).get("ahead") if device.get("ahead") else None
    if not mine:
        return None
    turns = [datetime.fromisoformat(turn["at"]) for turn in mine["turns"]]
    until = datetime.fromisoformat(mine["until"]) if mine["until"] else None
    quiet, read = _quiet_hours(device, playlist), _remembering(settings)
    return playlist_turns.meanwhile(
        playlist, read, record, shown, now, lambda at: _end_of(at, *quiet), turns, until
    )


def next_change(
    settings: Settings, device_id: str, now: datetime, by_itself: tuple[datetime | None] | None = None
) -> tuple[datetime | None, bool]:
    """When this screen changes next, as far as is known, and whether nothing else can change it sooner.

    `by_itself`: the frame shows the items of its playlist by itself, up to this moment or without end."""
    device = get_device(settings, device_id)
    shown = (get_device_state(settings, device_id).get("current_item") or {}).get("id")
    active = _override(settings, device_id)
    moments, sure = _from_rules(settings, device_id, now)
    sure = sure and not _may_change_by_itself(settings, shown)
    if active and active.get("waits_until"):
        moments.append(now + timedelta(seconds=active["seconds"]))  # the frame gets it now
    elif active and active.get("expires_at"):
        moments.append(datetime.fromisoformat(active["expires_at"]))
    playing = _playlist_on(settings, device)
    if by_itself is not None:
        moments.extend(moment for moment in by_itself if moment)
    elif playing and playing[1]:
        playlist, record = playing

        def read(design_id: str) -> dict | None:
            return _read_json(settings.data_dir / "designs" / design_id / "design.json", None)

        coming = playlist_turns.coming_up(playlist, read, record, shown, now)
        if coming:
            moment = _end_of(coming[0], *_quiet_hours(device, playlist)) or coming[0]
            if playlist_turns.item_seconds(playlist, shown) >= 60 * device["settings"]["checkin_minutes"]:
                moments.append(moment)
            else:
                sure = False  # it goes on faster than the frame looks, which is the choice of the user
    elif playing:
        sure = False
    return min(moments, default=None), sure


async def _schedule_tick(settings: Settings) -> None:
    """Get what comes from elsewhere, then let the screens go on."""
    now = datetime.now().astimezone()
    # A network folder can be slow or hang; the screens then go on with the copy.
    vault.sync_in_background(settings.data_dir, now)
    await _refresh_dynamic_designs(settings, now)
    await refresh_albums(settings, now)
    states = {}
    for rule in list_rules(settings):
        for entity in trigger_entities(rule["trigger"]):
            if entity not in states:
                states[entity] = await ha_client._ha_entity_state(settings, entity)
    play(settings, datetime.now().astimezone(), states)


def play(settings: Settings, now: datetime, states: dict | None = None) -> None:
    """Advance each assigned playlist and apply/restore targeted rule overrides, in one event-loop turn.

    Without `states` (a frame is waiting for its picture) the rules on Home Assistant stay as they were."""
    together.settle(settings)
    rules = list_rules(settings)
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

    missing = runtime.get("missing", {})
    if states is not None:
        missing = {
            entity: missing.get(entity) or now.isoformat()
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
        holds = None if states is None else _holds(rule["trigger"], states, missing, now)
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
            expired = expires is not None and now >= datetime.fromisoformat(
                state.get("waits_until") or expires
            )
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
            reached = _reached_by_itself(settings, device, playlist, record, shown, now)
            following = playlist_turns.turn(
                playlist, read_design, reached or record, reached["item"] if reached else shown, now
            )
            following = following or reached
            if following is None:
                continue
            if following["item"] != shown or not record.get("last_at"):
                display_item(
                    settings,
                    key,
                    read_design(following["item"]),
                    assignment={"type": "playlist", "playlist_id": playlist["id"]},
                )
                on_panel.by_itself(settings, key, following)
            playback.setdefault("screens", {})[key] = following
            changed = True

    for rule in rules:
        if not rule.get("enabled"):
            continue
        trigger = rule["trigger"]
        fire_key = None
        targets = rule.get("target_device_ids", ["simulator"])
        if trigger["type"] == "time":
            due = _due_since(rule, now)
            fire_key = due and f"{due.date().isoformat()} {trigger['at']}"
            previous = runtime.get("rules", {}).get(rule["id"], {}).get("fired")
            should_fire = (
                due is not None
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
            if _put_on_for_a_while(settings, runtime, rule, targets, now):
                runtime.setdefault("rules", {}).setdefault(rule["id"], {})["fired"] = now.isoformat()
            if fire_key or rule["id"] in begun:  # not when it comes back after another rule
                insights.rule_ran(settings, rule["id"])
            if fire_key:
                runtime.setdefault("rules", {}).setdefault(rule["id"], {})["fired"] = fire_key
            changed = True
    if changed:
        _write_schedule(playback_file, playback)
        _write_schedule(runtime_path, runtime)


async def _test_rule(settings: Settings, rule: dict) -> None:
    """Run a saved rule immediately using the same temporary override path."""
    if not rule.get("target_device_ids", ["simulator"]):
        raise HTTPException(422, "Choose a screen for this rule first")
    runtime_path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(runtime_path, {})
    if not isinstance(runtime, dict):
        runtime = {}
    targets = rule.get("target_device_ids", ["simulator"])
    for device_id in targets:
        get_device(settings, device_id)
    if not _put_on_for_a_while(settings, runtime, rule, targets, datetime.now().astimezone()):
        raise HTTPException(404, "Rule item not found")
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
    emptied = None
    while True:
        try:
            await _schedule_tick(settings)
        except Exception:  # noqa: BLE001 - keep the service alive after one bad rule
            _LOGGER.exception("PicPak playback scheduler could not complete this cycle")
        if emptied != (today := datetime.now().date()):
            emptied = today
            try:
                await asyncio.to_thread(item_bin.empty_old, settings)
            except OSError:
                _LOGGER.exception("Could not remove old items from the bin")
        await asyncio.sleep(15)
