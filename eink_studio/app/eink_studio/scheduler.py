from __future__ import annotations

import asyncio
import copy
import logging
import math
from collections.abc import Callable
from datetime import date, datetime, timedelta

from fastapi import HTTPException

from .config import Settings
from .schedule import (
    DURATIONS,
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
    update_device,
)

from eink_studio import (
    groups,
    ha_client,
    insights,
    item_bin,
    on_panel,
    playlist_turns,
    rule_messages,
    together,
    vault,
    wifi_frames,
)
from eink_studio.albums import refresh_albums
from eink_studio.refresh import DATED, _refresh_dynamic_designs
from eink_studio.render.dates import collections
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


def _gone(entity: str, missing: dict, now: datetime) -> bool:
    """Home Assistant cannot reach this entity for so long that it no longer counts."""
    since = missing.get(entity)
    return bool(since) and now - datetime.fromisoformat(since) >= _GONE_AFTER


def _holds(trigger: dict, met: dict, missing: dict, now: datetime) -> bool | None:
    """Is what a rule waits for so now? `met` says it per entity. None: that cannot be told, so it stays as it was."""
    known = [so for so in met.values() if so is not None]
    unsure = any(so is None and not _gone(entity, missing, now) for entity, so in met.items())
    if trigger.get("match") == "all":
        if False in known:
            return False
        return True if known and not unsure else None
    if True in known:
        return True
    return False if known and not unsure else None


def _lasting(trigger: dict, met: dict, kept: dict, missing: dict, now: datetime) -> dict:
    """The same as `met`, but an entity only counts once it was so for as long as the rule asks. One that cannot be
    reached for a moment keeps its time."""
    wait = timedelta(minutes=trigger.get("for_minutes", 0))
    if not wait:
        return met
    was = kept.get("since", {})
    kept["since"] = since = {
        entity: was.get(entity) or now.isoformat()
        for entity, so in met.items()
        if so or (so is None and entity in was and not _gone(entity, missing, now))
    }
    return {entity: so and now - datetime.fromisoformat(since[entity]) >= wait for entity, so in met.items()}


def _starts_with_news(rule: dict) -> bool:
    """This rule goes off when something happens, and not because it was so already when you saved it: a message that
    waits for someone, or one about something that took a while. A washing machine that stands still is no news."""
    duration = rule.get("duration", 600)
    lasting = rule["trigger"].get("for_minutes")
    return duration == "until_press" or (duration != "until_change" and bool(lasting))


def _news(trigger: dict, met: dict, lasting: dict, kept: dict, missing: dict, now: datetime) -> list[str]:
    """The entities that became what the rule waits for, since it saw them otherwise. Each counts by itself, so one
    rule can tell about the washing machine and the dryer; with "all" they count together."""
    if trigger.get("match") == "all":
        otherwise = met if _holds(trigger, met, missing, now) is False else {}
        there = lasting if _holds(trigger, lasting, missing, now) else {}
    else:
        otherwise = [entity for entity, so in met.items() if so is False]
        there = [entity for entity, so in lasting.items() if so]
    armed = kept.get("armed", [])
    kept["armed"] = armed = [entity for entity in met if entity in armed or entity in otherwise]
    return [entity for entity in there if entity in armed]


def _record(runtime: dict, rule: dict) -> dict:
    """What the app remembers of this rule. What it was waiting for ends when you change that, or switch it off."""
    kept = runtime.setdefault("rules", {}).setdefault(rule["id"], {})
    plan = [rule["trigger"], rule.get("duration", 600), bool(rule.get("enabled"))]
    if kept.get("plan") != plan:
        for key in ("since", "armed", "about", "waiting"):
            kept.pop(key, None)
        kept["plan"] = plan
    return kept


# How long after its time a rule still runs, at least: the app was just updating, or a source answered slowly.
_LATE = timedelta(minutes=10)
# A frame may come a little later than it was told to.
_GRACE = timedelta(minutes=10)


# How long a test shows something that stays until it changes back, when it is not so now.
_TEST_FOR = 120


def _days_of(rule: dict) -> list[int]:
    return rule["trigger"].get("days") or list(range(7))


def _next_day(settings: Settings, rule: dict, day: date) -> date | None:
    """The first day, from this one on, on which the time of a rule counts. None: no bin has to go out."""
    wanted = rule["trigger"].get("waste")
    if not wanted:
        days = _days_of(rule)
        return next(d for d in (day + timedelta(days=n) for n in range(7)) if d.weekday() in days)
    item = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None) or {}
    dates = (item.get("config") or item.get("template_values") or {}).get("events")
    ahead = timedelta(days=1 if wanted == "day_before" else 0)
    found = collections(dates, day + ahead)
    return found[0][0] - ahead if found else None


def _due_since(settings: Settings, rule: dict, now: datetime) -> datetime | None:
    """When the time of this rule came, while it is not too late to run it. None: not now."""
    hour, minute = map(int, rule["trigger"]["at"].split(":"))
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due > now:
        due -= timedelta(days=1)
    if _next_day(settings, rule, due.date()) != due.date():
        return None
    late = now - due
    if rule["trigger"].get("until"):  # between two times: also when it was saved or switched on in between
        return due if late < timedelta(seconds=rule["duration"]) else None
    if late < timedelta(minutes=1):
        return due
    duration = rule.get("duration", 600)
    lasts = max(DURATIONS) if duration == "until_press" else int(duration)
    if late >= max(_LATE, timedelta(seconds=lasts)):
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
    seconds = None if duration in ("until_change", "until_press") else int(duration)
    waits = duration == "until_press"
    hours = rule.get("trigger") or {}
    ends = _end_of(now, hours["at"], hours["until"]) if hours.get("until") else None
    overrides = runtime.setdefault("overrides", {})
    for device_id in targets:
        try:
            device = get_device(settings, device_id)
        except HTTPException:
            continue
        there = overrides.get(device_id, {})
        previous = there.get("assignment", device.get("assignment"))
        if waits:
            waiting = _record(runtime, rule).setdefault("waiting", [])
            if device_id not in waiting:
                waiting.append(device_id)
            shown = get_device_state(settings, device_id).get("current_item") or {}
            if there.get("rule_id") == rule["id"] and shown.get("id") == design["id"]:
                continue  # nobody took the last one away yet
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
            "until_change": duration == "until_change",
            **({"until_press": True} if waits else {}),
        }
        if ends:  # the clock says when it leaves, not when the frame got it
            overrides[device_id].update(expires_at=ends.isoformat(), until_time=True)
        elif seconds and wifi_frames.is_wifi_frame(device):
            # The frame is asleep. Its time starts when the frame shows it, if that is at its next visit.
            visit = timedelta(minutes=device["settings"]["checkin_minutes"]) * wifi_frames.STRETCH
            overrides[device_id].update(seconds=seconds, waits_until=(now + visit + _GRACE).isoformat())
    return True


def message_on(settings: Settings, device: dict) -> str | None:
    """The rule whose message is on this panel now, until someone presses the button. Not when the frame still has to
    fetch it: then nobody has seen it, and a press is for what is on the panel."""
    there = _override(settings, device["id"]) or {}
    if not there.get("until_press"):
        return None
    sleeps = wifi_frames.is_wifi_frame(device) or device.get("ble_address")
    if sleeps and device.get("sent_state") != get_device_state(settings, device["id"]).get("updated_at"):
        return None
    return there["rule_id"]


def dismiss(settings: Settings, rule_id: str) -> None:
    """Someone has seen this message, so it leaves every screen it waits on."""
    path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(path, {})
    runtime.get("rules", {}).get(rule_id, {})["waiting"] = []
    _write_schedule(path, runtime)
    play(settings, datetime.now().astimezone())


def no_longer_waiting(runtime: dict, device_ids: list[str]) -> bool:
    """You chose something else for these screens, so no message comes back on them. Did one wait there?"""
    found = False
    for kept in runtime.get("rules", {}).values():
        waiting = kept.get("waiting") or []
        if any(id_ in device_ids for id_ in waiting):
            kept["waiting"] = [id_ for id_ in waiting if id_ not in device_ids]
            found = True
    return found


def frame_has(settings: Settings, device_id: str, shown: str | None) -> None:
    """A frame fetched this state of its screen: something temporary on it starts to count now, and its button goes
    on from here."""
    device = get_device(settings, device_id)
    if device.get("follows") and shown == get_device_state(settings, device_id).get("updated_at"):
        update_device(settings, device_id, {"follows": None})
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
        day = _next_day(settings, rule, at.date())
        if day is None:
            continue
        at += day - at.date()
        if not _in_quiet_window(at, rule.get("quiet_start"), rule.get("quiet_end")):
            moments.append(at)
    return moments, sure


def _override(settings: Settings, device_id: str) -> dict | None:
    """Something that is on this screen for a while, in place of what belongs there."""
    return together.overrides(settings).get(device_id)


def _playlist_on(settings: Settings, device: dict) -> tuple[dict, dict, list[dict]] | None:
    """The playlist that moves this screen on now, its place in it (empty when it did not begin yet), and the
    screens that go through it together."""
    assignment = device.get("assignment") or {}
    playlist = next((p for p in list_playlists(settings) if p["id"] == assignment.get("playlist_id")), None)
    if not playlist or not playlist["enabled"] or not playlist["design_ids"]:
        return None
    company = together.company(settings, device["id"])
    if any(screen.get("paused") for screen in company) or _override(settings, device["id"]):
        return None
    record = _read_json(settings.data_dir / "playback.json", {}).get("screens", {}).get(device["id"], {})
    record = record if record.get("playlist_id") == playlist["id"] else {}
    return together.paced(playlist, company), record, company


def _end_of(moment: datetime, start: str | None, end: str | None) -> datetime | None:
    """When the hours from `start` to `end` around this moment are over; None when it is not in them."""
    if not _in_quiet_window(moment, start, end):
        return None
    hour, minute = map(int, end.split(":"))
    after = moment.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return after + timedelta(days=after <= moment)


def _quiet_hours(screens: list[dict], playlist: dict, applied: bool = False) -> list[tuple[str, str]]:
    """The hours, from and to, in which the playlist stands still. With `applied`: as the screens have them now.

    Screens that go through it together rest together, or their pictures would no longer belong to each other. That
    also goes for the night of a frame, in which it does not check in."""
    hours = []
    for screen in screens:
        wanted = (applied and screen.get("applied_settings")) or screen["settings"]
        quiet, night = wanted["quiet"], wanted.get("night")
        hours.append((quiet["from"] or playlist.get("quiet_start"), quiet["to"] or playlist.get("quiet_end")))
        if len(screens) > 1 and night:
            hours.append((night["from"], night["to"]))
    return [(start, end) for start, end in dict.fromkeys(hours) if start and end]


def _after(moment: datetime, hours: list[tuple[str, str]]) -> datetime | None:
    """When this moment is no longer in any of these hours; None when it is not in them."""
    end = None
    for _ in range(2 * len(hours)):  # one can begin where another ends
        later = next((at for pair in hours if (at := _end_of(end or moment, *pair))), None)
        if later is None:
            return end
        end = later
    return end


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
    playlist, record, company = playing
    shown = (get_device_state(settings, device_id).get("current_item") or {}).get("id")
    read = _remembering(settings)
    quiet, night = _quiet_hours(company, playlist), device["settings"].get("night")
    interval = timedelta(minutes=device["settings"]["checkin_minutes"])

    def rest(moment: datetime, item_id: str) -> datetime:
        """From when the panel may change again. It never does so more often than the frame checks in, unless the
        item itself has less time than that left: how often a panel is drawn is up to the battery too."""
        fast = playlist_turns.item_seconds(playlist, item_id) < interval.total_seconds()
        return moment + interval if fast else moment

    rules, _ = _from_rules(settings, device_id, now)
    ends = min(rules, default=None)
    line = playlist_turns.future(playlist, read, record, shown, now, lambda at: _after(at, quiet))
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
            plain = not (night or rules or quiet)
            plain = plain and not any(o.get("when") for o in (playlist.get("item_settings") or {}).values())
            return rows, moment, int((moment - rows[0][0]).total_seconds()) if plain else 0
        rows.append((moment, design))
        last, ready = item_id, rest(moment, item_id)
    return rows, ends, 0


def _reached_by_itself(
    settings: Settings,
    device: dict,
    playlist: dict,
    quiet: list[tuple[str, str]],
    record: dict,
    shown: str | None,
    now: datetime,
) -> dict | None:
    """Where this screen is in its playlist when its frame went on by itself while the app was away, see ahead.py."""
    # The list of screens has only a summary.
    mine = get_device(settings, device["id"]).get("ahead") if device.get("ahead") else None
    if not mine:
        return None
    turns = [datetime.fromisoformat(turn["at"]) for turn in mine["turns"]]
    until = datetime.fromisoformat(mine["until"]) if mine["until"] else None
    read = _remembering(settings)
    return playlist_turns.meanwhile(
        playlist, read, record, shown, now, lambda at: _after(at, quiet), turns, until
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
        playlist, record, company = playing

        def read(design_id: str) -> dict | None:
            return _read_json(settings.data_dir / "designs" / design_id / "design.json", None)

        coming = playlist_turns.coming_up(playlist, read, record, shown, now)
        if coming:
            moment = _after(coming[0], _quiet_hours(company, playlist)) or coming[0]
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
    entities = {}
    for rule in list_rules(settings):
        for entity in trigger_entities(rule["trigger"]):
            if entity not in entities:
                entities[entity] = await ha_client._ha_entity(settings, entity)
    play(settings, datetime.now().astimezone(), entities)


def play(settings: Settings, now: datetime, entities: dict | None = None) -> None:
    """Advance each assigned playlist and apply/restore targeted rule overrides, in one event-loop turn.

    Without `entities`, as Home Assistant has them, the rules on those stay as they were: a frame is waiting for its
    picture."""
    states = (
        None if entities is None else {id_: (found or {}).get("state") for id_, found in entities.items()}
    )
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
    changed, before = False, copy.deepcopy(runtime)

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

    # Which rules on a Home Assistant state apply now: switched on, within their hours and with that state. Others
    # go off when something happens. `about`: the entities for which that is so.
    begun, applies, about = set(), {}, {}
    for rule in rules:
        kept, trigger = _record(runtime, rule), rule["trigger"]
        if trigger["type"] != "state":
            continue
        may = bool(rule.get("enabled")) and not _in_quiet_window(
            now, rule.get("quiet_start"), rule.get("quiet_end")
        )
        met, lasting, holds = {}, {}, None
        if states is not None:
            met = {entity: _meets(trigger, states.get(entity)) for entity in trigger_entities(trigger)}
            lasting = _lasting(trigger, met, kept, missing, now)
        if _starts_with_news(rule):
            if states is None or not rule.get("enabled"):
                continue
            news = _news(trigger, met, lasting, kept, missing, now)
            if news and may:
                kept["armed"] = [entity for entity in kept["armed"] if entity not in news]
                begun.add(rule["id"])
                about[rule["id"]] = news
            continue
        if states is not None:
            holds = _holds(trigger, lasting, missing, now)
            about[rule["id"]] = [entity for entity, so in lasting.items() if so]
        if holds is None:
            holds = bool(kept.get("held"))
        applies[rule["id"]] = active = bool(holds) and may
        if active and not kept.get("active"):
            begun.add(rule["id"])
        if (kept.get("held"), kept.get("active")) != (holds, active):
            kept.update(held=holds, active=active)
            changed = True
    # And the rules between two times that are in them now.
    within = {
        rule["id"]
        for rule in rules
        if rule.get("enabled") and rule["trigger"].get("until") and _due_since(settings, rule, now)
    }
    freed = set()
    waiting_on = {rule["id"]: runtime["rules"][rule["id"]].get("waiting") or [] for rule in rules}
    for rule_id, kept in runtime.get("rules", {}).items():
        if rule_id not in waiting_on:
            kept.pop("waiting", None)  # deleted, and it does not wait again when you undo that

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
        elif state.get("until_press"):
            expired = device["id"] not in waiting_on.get(state.get("rule_id"), [])
        elif state.get("until_time") and state.get("rule_id") not in within:
            expired = True  # the rule was switched off or changed, or no bin has to go out after all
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

    # Each screen has its own place in its playlist. Those of a group that play it together have the same one.
    inventory = get_devices(settings)
    companies = together.companies(inventory, runtime.get("overrides", {}))
    screens = playback.setdefault("screens", {})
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
        waiting = {device["id"]: device for device in assigned if device["id"] in targets}
        while waiting:
            first = next(iter(waiting))
            company = companies.get(first) or [waiting[first]]
            here = [waiting.pop(device["id"]) for device in company if device["id"] in waiting]
            quiet = _quiet_hours(company, playlist, applied=True)
            if any(device.get("paused") for device in company) or _after(now, quiet):
                continue
            # One that just joined the others takes their place in the playlist.
            here.sort(key=lambda d: screens.get(d["id"], {}).get("playlist_id") != playlist["id"])
            lead, pace = here[0], together.paced(playlist, company)
            record = screens.get(lead["id"], {})
            if record.get("playlist_id") != playlist["id"]:
                record = playback.get(playlist["id"], {})
            shown = (get_device_state(settings, lead["id"]).get("current_item") or {}).get("id")
            went = [_reached_by_itself(settings, d, pace, quiet, record, shown, now) for d in here]
            # One frame can have had more images than another; the others get the rest at their next check-in.
            reached = max(
                filter(None, went), key=lambda r: datetime.fromisoformat(r["last_at"]), default=None
            )
            following = playlist_turns.turn(
                pace, read_design, reached or record, reached["item"] if reached else shown, now
            )
            place = following or reached
            if place is None and len(company) > 1 and record.get("item"):
                place = record  # nothing moves; only who joined just now still has to get there
            for device in company if place else []:
                key = device["id"]
                if screens.get(key) == place:
                    continue
                on = (get_device_state(settings, key).get("current_item") or {}).get("id")
                if device in here and (place["item"] != on or not record.get("last_at")):
                    display_item(
                        settings, key, read_design(place["item"]), assignment=device.get("assignment")
                    )
                    on_panel.by_itself(settings, key, place)
                screens[key] = place
                changed = True

    for rule in rules:
        trigger = rule["trigger"]
        kept = runtime["rules"][rule["id"]]
        if not rule.get("enabled"):
            if trigger.get("until") and kept.pop("fired", None):
                changed = True  # switched on again between its times, it shows again
            continue
        fire_key, back = None, False
        targets = rule.get("target_device_ids", ["simulator"])
        if trigger["type"] == "time":
            due = _due_since(settings, rule, now)
            fire_key = due and f"{due.date().isoformat()} {trigger['at']}"
            previous = kept.get("fired")
            should_fire = (
                due is not None
                and previous != fire_key
                and not _in_quiet_window(now, rule.get("quiet_start"), rule.get("quiet_end"))
            )
            back = not should_fire and previous == fire_key and rule["id"] in within
        else:
            should_fire = rule["id"] in begun
            back = not should_fire and rule.get("duration") == "until_change" and applies[rule["id"]]
        overrides = runtime.get("overrides", {}).values()
        showing = bool(waiting_on[rule["id"]]) or any(o.get("rule_id") == rule["id"] for o in overrides)
        if should_fire:
            subjects = about.get(rule["id"], [])
            if _starts_with_news(rule) and showing:
                # The last one is still there, and this comes on top of it.
                subjects = [*(s for s in kept.get("about", []) if s not in subjects), *subjects]
            _say(settings, rule, kept, subjects, entities, now)
        else:
            # Another rule was on this screen for a while; this one still applies, so it comes back.
            targets = [id_ for id_ in targets if id_ in freed and (back or id_ in waiting_on[rule["id"]])]
            subjects = about.get(rule["id"])
            if showing and subjects and subjects != kept.get("about", subjects):
                if rule_messages.has_places(settings, rule["design_id"]):  # another window is open now
                    _say(settings, rule, kept, subjects, entities, now)
        if targets:
            _put_on_for_a_while(settings, runtime, rule, targets, now)
            if should_fire:  # not when it comes back after another rule
                insights.rule_ran(settings, rule["id"])
                kept["fired"] = fire_key or now.isoformat()
            changed = True
    if changed or runtime != before:
        _write_schedule(playback_file, playback)
        _write_schedule(runtime_path, runtime)


def _say(settings: Settings, rule: dict, kept: dict, subjects: list[str], entities: dict | None, now) -> None:
    """Write in the message of a rule what it is about now, and when that was."""
    kept["about"] = subjects
    if rule_messages.is_message(settings, rule["design_id"]):
        seen = {id_: (entities or {}).get(id_) for id_ in subjects}
        rule_messages.write(settings, rule["design_id"], rule_messages.about(seen, now), now)


async def subjects_now(settings: Settings, rule: dict) -> tuple[list[str], dict]:
    """What a message of this rule would be about if it went off now: what is so already, else the first one."""
    trigger = rule["trigger"]
    ids = trigger_entities(trigger)
    found = await asyncio.gather(*(ha_client._ha_entity(settings, id_) for id_ in ids))
    entities = dict(zip(ids, found))
    so = [id_ for id_ in ids if _meets(trigger, (entities[id_] or {}).get("state"))]
    return ids if trigger.get("match") == "all" else so or ids[:1], entities


async def _test_rule(settings: Settings, rule: dict) -> None:
    """Run a saved rule immediately using the same temporary override path."""
    if not rule.get("target_device_ids", ["simulator"]):
        raise HTTPException(422, "Choose a screen for this rule first")
    targets = rule.get("target_device_ids", ["simulator"])
    for device_id in targets:
        get_device(settings, device_id)
    saved = rule.get("trigger") is not None  # not a message or an item for now
    subjects, entities = await subjects_now(settings, rule) if saved else ([], {})
    now = datetime.now().astimezone()
    runtime_path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(runtime_path, {})
    if not isinstance(runtime, dict):
        runtime = {}
    if saved:
        kept = _record(runtime, rule)
        _say(settings, rule, kept, subjects, entities, now)
        if rule["trigger"].get("until"):
            rule = {**rule, "trigger": None, "duration": 600}  # a look at it, not the whole evening
        elif rule.get("duration") == "until_change" and not kept.get("active"):
            rule = {**rule, "duration": _TEST_FOR}  # it would be gone before a frame could show it
    if not _put_on_for_a_while(settings, runtime, rule, targets, now):
        raise HTTPException(404, "Rule item not found")
    _write_schedule(runtime_path, runtime)


def _sync_playlist_devices(settings: Settings, playlist: dict) -> None:
    """Keep screen assignments and the playlist target list in sync. A group that gets it as a whole plays it
    together."""
    targets = set(playlist.get("target_device_ids", []))
    has_it, new, active = set(), [], together.overrides(settings)
    for device in get_devices(settings):
        assignment = device.get("assignment") or {}
        if assignment.get("type") == "playlist" and assignment.get("playlist_id") == playlist["id"]:
            has_it.add(device["id"])
        elif (
            device["id"] in targets and together.belongs(device, active).get("playlist_id") != playlist["id"]
        ):
            new.append(device["id"])
    for id_ in has_it - targets:
        set_assignment(settings, id_, None)
    for id_ in new:
        group = groups.group_of(settings, id_)
        whole = group and set(group["device_ids"]) <= set(new)
        mine = {"slice": groups.part(group, id_)} if whole else {}
        set_assignment(settings, id_, {"type": "playlist", "playlist_id": playlist["id"], **mine})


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
