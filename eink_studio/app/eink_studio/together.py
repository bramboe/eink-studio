"""Keeps what the screens of a group show in step with the group.

A screen that shows its part of one picture remembers which part, and of which group. The group can change after
that: another order, another space between the frames, a screen more or less. `settle` then puts the right part on
every screen. Doing it again changes nothing, so the app does it whenever something may have changed.

In a playlist those screens are company for each other: one place in the list, so one order and one moment for all.
"""

from __future__ import annotations

from . import wifi_frames
from .config import Settings
from .devices import display_item, get_device_state, list_devices, set_assignment
from .groups import list_groups, part, share
from .storage import _read_json, write_json


def _runtime(settings: Settings) -> dict:
    runtime = _read_json(settings.data_dir / "rule-runtime.json", {})
    return runtime if isinstance(runtime, dict) else {}


def overrides(settings: Settings) -> dict[str, dict]:
    """What is on a screen for a while, and what it goes back to, per screen."""
    return _runtime(settings).get("overrides") or {}


def belongs(screen: dict, active: dict[str, dict]) -> dict:
    """What belongs on this screen: what it goes back to when something is on it for a while."""
    there = active.get(screen["id"])
    return (there["assignment"] if there else screen.get("assignment")) or {}


def companies(screens: list[dict], active: dict[str, dict]) -> dict[str, list[dict]]:
    """Per screen all screens that go through a playlist with it, or show one picture with it, itself included.
    A screen on its own is not in here."""
    found: dict[tuple, list[dict]] = {}
    for screen in screens:
        own = belongs(screen, active)
        group = (own.get("slice") or {}).get("group")
        if group and not screen.get("removing"):
            found.setdefault((group, own.get("playlist_id"), own.get("item_id")), []).append(screen)
    return {screen["id"]: rows for rows in found.values() for screen in rows}


def company(settings: Settings, device_id: str) -> list[dict]:
    """This screen and those that go along with it."""
    screens = list_devices(settings)
    mine = companies(screens, overrides(settings)).get(device_id)
    return mine or [screen for screen in screens if screen["id"] == device_id]


def paced(playlist: dict, screens: list[dict]) -> dict:
    """The playlist as these screens can follow it together: no item goes by before the frame that checks in least
    often could show it. A frame on its own skips items then; together they would each skip others."""
    slowest = max(
        (60 * s["settings"]["checkin_minutes"] for s in screens if wifi_frames.is_wifi_frame(s)), default=0
    )
    if len(screens) < 2 or not slowest:
        return playlist
    own = {
        id_: {**row, "seconds": max(row["seconds"], slowest)} if row.get("seconds") else row
        for id_, row in (playlist.get("item_settings") or {}).items()
    }
    return {
        **playlist,
        "interval_seconds": max(playlist["interval_seconds"], slowest),
        "item_settings": own,
    }


def _give(settings: Settings, device: dict, before: dict, after: dict) -> None:
    runtime = _runtime(settings)
    active = (runtime.get("overrides") or {}).get(device["id"])
    if active:  # it comes back later, and then as the right part
        active["assignment"] = after
        write_json(settings.data_dir / "rule-runtime.json", runtime)
        return
    set_assignment(settings, device["id"], after)
    shown = (get_device_state(settings, device["id"]).get("current_item") or {}).get("id")
    design = _read_json(settings.data_dir / "designs" / str(shown) / "design.json", None)
    if design and share(before, design) != share(after, design):
        display_item(settings, device["id"], design, slice_info=share(after, design), redraw=True)


def settle(settings: Settings) -> None:
    """Give every screen the part its group says it has. A screen that left its group shows the whole picture."""
    groups = {id_: group for group in list_groups(settings) for id_ in group["device_ids"]}
    active = overrides(settings)
    for device in list_devices(settings):
        assignment = belongs(device, active)
        mine = assignment.get("slice")
        if not mine or not mine.get("group") or device.get("removing"):
            continue
        group = groups.get(device["id"])
        right = part(group, device["id"]) if group and group["id"] == mine["group"] else None
        if right != mine:
            _give(settings, device, assignment, {**assignment, "slice": right})


def shown_together(settings: Settings, group: dict) -> dict | None:
    """What the screens of this group show as one picture, without the part of each; None when they do not."""
    active = overrides(settings)
    for device in list_devices(settings):
        assignment = belongs(device, active)
        if (assignment.get("slice") or {}).get("group") == group["id"]:
            return {key: value for key, value in assignment.items() if key != "slice"}
    return None
