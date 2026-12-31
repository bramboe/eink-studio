"""Which item of a playlist has its turn on a screen, and when the next one comes.

An item can have its own days and hours, its own time on the screen, and can be skipped while it has nothing
to show. The same few functions decide for the scheduler, the button and what the app says comes next.
Nothing here writes to disk. ui/playlist-times.js holds the same rule for days and hours, for the day preview.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Iterator
from datetime import datetime, time, timedelta

# Items that can be empty, the text that holds their content, and what that says when there is nothing.
EMPTY_WORDS = {
    "reminders": ("items", {"", "Nothing on this list"}),
    "agenda": ("events", {"", "No events"}),
    "weekly_menu": ("days", {"", "—"}),
}

# So many turns the app catches up with after it was away: two weeks of a playlist that goes on every ten minutes.
MOST = 2000


def is_empty(design: dict) -> bool:
    """The item has nothing to show now. Only for kinds that can be empty; a photo never is."""
    field, words = EMPTY_WORDS.get(design.get("template") or "", (None, None))
    if field is None:
        return False
    text = str((design.get("config") or design.get("template_values") or {}).get(field) or "")
    return all(line.strip() in words for line in text.splitlines())


def in_window(when: dict | None, moment: datetime) -> bool:
    """Is this moment within an item's days and hours? Hours past midnight belong to the day they start on."""
    if not when:
        return True
    days, start, end = when.get("days") or range(7), when.get("from"), when.get("to")
    today = moment.weekday()
    if not start or not end:
        return today in days
    clock, first, last = moment.time(), time.fromisoformat(start), time.fromisoformat(end)
    if first < last:
        return today in days and first <= clock < last
    return (today in days and clock >= first) or ((today - 1) % 7 in days and clock < last)


def _setting(playlist: dict, item_id: str) -> dict:
    return (playlist.get("item_settings") or {}).get(item_id) or {}


def may_show(playlist: dict, item_id: str, design: dict | None, now: datetime) -> bool:
    own = _setting(playlist, item_id)
    if not design or not in_window(own.get("when"), now):
        return False
    return not (own.get("skip_empty") and is_empty(design))


def item_seconds(playlist: dict, item_id: str) -> int:
    return int(_setting(playlist, item_id).get("seconds") or playlist["interval_seconds"])


def current_index(playlist: dict, record: dict, shown: str | None) -> int | None:
    """The place of the item on the screen; by its id, because the playlist may have been edited since."""
    ids = playlist["design_ids"]
    for known in (shown, record.get("item")):
        if known in ids:
            return ids.index(known)
    index = record.get("index")
    return index % len(ids) if type(index) is int else None


def _last_at(record: dict, now: datetime) -> datetime | None:
    try:
        # In the local time of now: days and hours are the clock on the wall.
        return datetime.fromisoformat(record["last_at"]).astimezone(now.tzinfo)
    except (KeyError, TypeError, ValueError):
        return None


def due_at(playlist: dict, record: dict, shown: str | None, now: datetime) -> datetime:
    last, index = _last_at(record, now), current_index(playlist, record, shown)
    if last is None or index is None:
        return now
    return last + timedelta(seconds=item_seconds(playlist, playlist["design_ids"][index]))


def turn(
    playlist: dict, designs: Callable[[str], dict | None], record: dict, shown: str | None, now: datetime
) -> dict | None:
    """The new place of a screen in its playlist, or None while the item on it stays.

    It moves on when the item's time is up, when the item may no longer show, or when the hours of another
    item begin. With nothing else to show, the last image stays."""
    ids = playlist["design_ids"]
    if not ids:
        return None

    def fits(item_id: str) -> bool:
        return may_show(playlist, item_id, designs(item_id), now)

    index, last = current_index(playlist, record, shown), _last_at(record, now)
    current = ids[index] if index is not None else None
    # Something else on the screen, or its item left the playlist: it starts now.
    started = last is not None and shown in ids
    if index is not None and shown not in ids and record.get("item") not in ids:
        index -= 1  # the item that took the place of the removed one is next
    due = not started or now >= due_at(playlist, record, shown, now)

    def begins(item_id: str) -> bool:
        when = _setting(playlist, item_id).get("when") or {}
        return bool(when.get("from")) and in_window(when, now) and not in_window(when, last)

    # An item you put on yourself stays for its time, also outside its hours.
    by_hand = started and not due and record.get("by_hand")
    opened = [i for i in ids if i != current and begins(i) and fits(i)] if started and not by_hand else []
    if not due and not opened and (by_hand or fits(current)):
        return None
    began = _began(due_at(playlist, record, shown, now), last, now) if started else now
    return _advance(playlist, record, index, fits, began, opened)


def _began(due: datetime, last: datetime, now: datetime) -> datetime:
    """The moment a turn counts from. The app looks every few seconds, but a frame that goes on by itself does so at
    the exact time; without this they would drift apart. Days and hours always change on a whole minute."""
    if timedelta(0) <= now - due < timedelta(minutes=1):
        return due
    return max(last, now.replace(second=0, microsecond=0))


def step(
    playlist: dict,
    designs: Callable[[str], dict | None],
    record: dict,
    shown: str | None,
    now: datetime,
    back: bool = False,
) -> dict:
    """The next or previous item, for the button: the time is not up yet, but someone asks for it."""
    ids = playlist["design_ids"]

    def fits(item_id: str) -> bool:
        return may_show(playlist, item_id, designs(item_id), now)

    index = current_index(playlist, record, shown)
    if back and index is not None:
        for offset in range(1, len(ids)):
            place = (index - offset) % len(ids)
            if fits(ids[place]):
                return place_record(playlist, place, now, record)
    return _advance(playlist, record, index, fits, now, []) or place_record(playlist, index or 0, now, record)


def place_record(
    playlist: dict, index: int, now: datetime, record: dict | None = None, by_hand: bool = False
) -> dict:
    """What playback.json keeps for a screen that starts showing item number index at this moment."""
    item_id = playlist["design_ids"][index]
    kept = {"playlist_id": playlist["id"], "index": index, "item": item_id, "last_at": now.isoformat()}
    if by_hand:
        kept["by_hand"] = True
    if playlist.get("order") == "shuffled":
        kept["to_go"] = [i for i in (record or {}).get("to_go") or [] if i != item_id]
    return kept


def _advance(playlist, record, index, fits, now, opened) -> dict | None:
    ids = playlist["design_ids"]
    current = ids[index] if index is not None else None
    if opened:
        return place_record(playlist, ids.index(opened[0]), now, record)
    if playlist.get("order") != "shuffled":
        start = -1 if index is None else index
        for offset in range(1, len(ids) + 1):
            place = (start + offset) % len(ids)
            if fits(ids[place]):
                return place_record(playlist, place, now, record)
        return None
    # Shuffled: every item once before any comes back. The rest of the round is kept, so "next" is known.
    to_go = [i for i in record.get("to_go") or [] if i in ids]
    choice = next((i for i in to_go if i != current and fits(i)), None)
    if choice is None:
        to_go = list(ids)
        random.Random(f"{playlist['id']}{record.get('last_at')}{current}").shuffle(to_go)
        choice = next((i for i in to_go if i != current and fits(i)), None)
        if choice is None:
            if current is None or not fits(current):
                return None
            choice = current
    return place_record(playlist, ids.index(choice), now, {"to_go": to_go})


def coming_up(
    playlist: dict, designs: Callable[[str], dict | None], record: dict, shown: str | None, now: datetime
) -> tuple[datetime, str] | None:
    """When the next change comes and to which item, as things are now. None: this item stays."""
    index = current_index(playlist, record, shown)
    if index is None or not record.get("last_at"):
        return None
    current, due = playlist["design_ids"][index], due_at(playlist, record, shown, now)
    horizon = max(due, now) + timedelta(days=7)
    moments = {max(due, now)}
    hours = {
        clock
        for own in (playlist.get("item_settings") or {}).values()
        if (when := own.get("when"))
        for clock in (when.get("from") or "00:00", when.get("to") or "00:00")
    }
    for offset in range((horizon.date() - now.date()).days + 1):
        day = now + timedelta(days=offset)
        for clock in hours:
            at = time.fromisoformat(clock)
            moment = day.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
            if now < moment <= horizon:
                moments.add(moment)
    for moment in sorted(moments):
        following = turn(playlist, designs, record, shown, moment)
        if following and following["item"] != current:
            return moment, following["item"]
    return None


def future(
    playlist: dict,
    designs: Callable[[str], dict | None],
    record: dict,
    shown: str | None,
    now: datetime,
    quiet_end: Callable[[datetime], datetime | None],
) -> Iterator[tuple[datetime, str]]:
    """Every item that follows and when, as things are now. `quiet_end` tells when the quiet hours around a moment
    are over; None when it is not in them."""
    for moment, following in _places(playlist, designs, record, shown, now, quiet_end):
        yield moment, following["item"]


def _places(playlist, designs, record, shown, now, quiet_end) -> Iterator[tuple[datetime, dict]]:
    moment = now
    while coming := coming_up(playlist, designs, record, shown, moment):
        moment = quiet_end(coming[0]) or coming[0]
        following = turn(playlist, designs, record, shown, moment)
        if following is None:
            continue  # by the end of the quiet hours it stays after all
        record, before, shown = following, shown, following["item"]
        if shown != before:
            yield moment, record


def meanwhile(
    playlist: dict,
    designs: Callable[[str], dict | None],
    record: dict,
    shown: str | None,
    now: datetime,
    quiet_end: Callable[[datetime], datetime | None],
    turns: list[datetime],
    until: datetime | None,
) -> dict | None:
    """The place a frame has reached by itself while the app was away. None: it did not.

    Without this the app would go on where it stopped, and take the frame back with it. `turns` are the moments at
    which the frame went on. From `until` it could not, so what came next is still to come."""
    last = _last_at(record, now)
    if last is None or shown not in playlist["design_ids"] or not any(last < at <= now for at in turns):
        return None
    reached = None
    places = _places(playlist, designs, record, shown, last, quiet_end)
    for moment, following in itertools.islice(places, MOST):
        if moment > now or (until and moment >= until):
            break
        reached = following
    return reached
