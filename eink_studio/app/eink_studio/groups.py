"""Screens that hang side by side as one: which ones, from left to right, and how far apart.

A screen is in one group at most. A group of fewer than two screens does not exist, so removing screens ends it.
What the screens of a group show is kept with the screens themselves; together.py keeps the two in step.
"""

from __future__ import annotations

import time
import uuid

from .config import Settings
from .storage import _read_json, transaction, write_json

MOST = 4  # as many screens as one photo goes over
MOST_GAP = 200  # millimetres between two pictures
_FILE = "groups.json"


class GroupError(ValueError):
    """This group cannot be; the text says why, for the user."""


def list_groups(settings: Settings) -> list[dict]:
    groups = _read_json(settings.data_dir / _FILE, [])
    return groups if isinstance(groups, list) else []


def group_of(settings: Settings, device_id: str) -> dict | None:
    return next((group for group in list_groups(settings) if device_id in group["device_ids"]), None)


def group_with(settings: Settings, device_ids: list[str]) -> dict | None:
    """The group of exactly these screens, in whatever order they are named."""
    return next(
        (group for group in list_groups(settings) if set(group["device_ids"]) == set(device_ids)), None
    )


def part(group: dict, device_id: str) -> dict:
    """Which part of one picture this screen shows; kept with what is on it (see together.py)."""
    ids = group["device_ids"]
    return {
        "index": ids.index(device_id),
        "count": len(ids),
        "gap_mm": group["gap_mm"],
        "group": group["id"],
    }


def share(assignment: dict | None, design: dict) -> dict | None:
    """Which part of this item a screen with this assignment shows; None: all of it. In a playlist only the photos
    run over the screens of a group. An agenda in strips cannot be read, so the rest is whole on each of them."""
    mine = (assignment or {}).get("slice")
    if not mine or ((assignment or {}).get("type") == "playlist" and design.get("type", "photo") != "photo"):
        return None
    return mine


def _checked(groups: list[dict], group: dict, known: dict[str, str]) -> dict:
    """`known`: the name of every screen there is."""
    name, ids, gap = group["name"], group["device_ids"], group["gap_mm"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        raise GroupError("Enter a name of up to 60 characters")
    if not isinstance(ids, list) or any(not isinstance(id_, str) or id_ not in known for id_ in ids):
        raise GroupError("Choose screens that are in the app")
    if not 2 <= len(ids) <= MOST or len(set(ids)) != len(ids):
        raise GroupError(f"A group has 2 to {MOST} different screens")
    if type(gap) is not int or not 0 <= gap <= MOST_GAP:
        raise GroupError(f"The space between the pictures is 0 to {MOST_GAP} whole millimetres")
    for other in groups:
        taken = next((id_ for id_ in ids if id_ in other["device_ids"]), None)
        if other["id"] != group["id"] and taken:
            raise GroupError(f"{known[taken]} is already in the group {other['name']}")
    return {**group, "name": name.strip()}


@transaction(_FILE)
def save_group(settings: Settings, values: dict, known: dict[str, str], group_id: str | None = None) -> dict:
    """Make a group, or change what `values` names of the one with this ID."""
    groups = list_groups(settings)
    before = next((group for group in groups if group["id"] == group_id), None)
    if group_id is not None and before is None:
        raise KeyError(group_id)
    start = before or {"id": uuid.uuid4().hex, "name": None, "device_ids": None, "gap_mm": 0}
    group = _checked(groups, {**start, **values, "id": start["id"]}, known)
    kept = [group if row["id"] == group["id"] else row for row in groups]
    write_json(settings.data_dir / _FILE, kept if before else [*groups, group])
    return group


@transaction(_FILE)
def remove_group(settings: Settings, group_id: str) -> None:
    groups = list_groups(settings)
    if all(group["id"] != group_id for group in groups):
        raise KeyError(group_id)
    write_json(settings.data_dir / _FILE, [group for group in groups if group["id"] != group_id])


@transaction(_FILE)
def leave(settings: Settings, device_id: str) -> None:
    """This screen is gone. The others stay a group while there are two or more."""
    groups = list_groups(settings)
    if all(device_id not in group["device_ids"] for group in groups):
        return
    left = [{**g, "device_ids": [id_ for id_ in g["device_ids"] if id_ != device_id]} for g in groups]
    write_json(settings.data_dir / _FILE, [group for group in left if len(group["device_ids"]) > 1])


def side_by_side(settings: Settings, screens: list[dict]) -> list[dict]:
    """The screens in the order of the app, those of a group together and from left to right. Each one tells which
    group it is in."""
    groups = list_groups(settings)
    by_id = {screen["id"]: screen for screen in screens}
    placed: dict[str, dict] = {}
    for screen in screens:
        group = next((g for g in groups if screen["id"] in g["device_ids"]), None)
        for id_ in group["device_ids"] if group else [screen["id"]]:
            if id_ in by_id and id_ not in placed:
                mine = {**part(group, id_), "name": group["name"]} if group else None
                placed[id_] = {**by_id[id_], "group": mine}
    return list(placed.values())


class Pairing:
    """While someone makes a group in the app, the button of a frame says "this one is next" and nothing else, and two
    frames that are tapped against each other say "we belong together". Which of those two hangs on the left they
    cannot know, so the person still has to say that.

    The app asks for what was heard again and again. When it stops asking, because the page is gone, the buttons do
    their own work again after a while. That is not at once: a phone sleeps while you walk to the next frame."""

    KEEP = 120
    # Seconds between two knocks that were one. Both frames feel it at the same moment and tell how long ago it was;
    # the rest is the time a report is on its way, which over Bluetooth can be more than a second.
    TOGETHER = 2.0
    SAME = 1.0  # a frame that told about a knock twice, because it missed the answer

    def __init__(self) -> None:
        self._until = 0.0
        self._count = 0
        self._heard: list[tuple[int, dict]] = []
        self._knocks: dict[str, dict] = {}  # the last one of every frame

    def listen(self, after: int | None = None) -> dict:
        """What came after this number, in order. Without one: start here. A `press` and a `knock` are of one screen,
        and a `tap` is of two that felt a knock at the same moment."""
        now = time.monotonic()
        if now > self._until:
            self._heard, self._knocks = [], {}
        self._until = now + self.KEEP
        # A higher number than ours is from before the app started again.
        start = self._count if after is None else 0 if after > self._count else after
        return {"number": self._count, "heard": [what for number, what in self._heard if number > start]}

    def stop(self) -> None:
        self._until = 0.0

    def listening(self) -> bool:
        return time.monotonic() <= self._until

    def _note(self, kind: str, *device_ids: str) -> None:
        self._count += 1
        self._heard = [*self._heard[-50:], (self._count, {"kind": kind, "device_ids": list(device_ids)})]

    def takes(self, device_id: str) -> bool:
        """This press is for the group that is being made, so the button does nothing else."""
        if not self.listening():
            return False
        self._note("press", device_id)
        return True

    def knocked(self, device_id: str, ago: float) -> bool:
        """A frame felt a knock, so many seconds ago. False: nobody is making a group."""
        if not self.listening():
            return False
        at = time.monotonic() - ago
        mine = self._knocks.get(device_id)
        if mine and abs(mine["at"] - at) < self.SAME:
            return True
        near = [
            (abs(knock["at"] - at), other)
            for other, knock in self._knocks.items()
            if other != device_id and not knock["matched"] and abs(knock["at"] - at) <= self.TOGETHER
        ]
        self._knocks[device_id] = {"at": at, "matched": bool(near)}
        if near:
            other = min(near)[1]
            self._knocks[other]["matched"] = True
            self._note("tap", other, device_id)
        else:
            self._note("knock", device_id)
        return True
