"""Keeps what the screens of a group show in step with the group.

A screen that shows its part of one picture remembers which part, and of which group. The group can change after
that: another order, another space between the frames, a screen more or less. `settle` then puts the right part on
every screen. Doing it again changes nothing, so the app does it whenever something may have changed.
"""

from __future__ import annotations

from .config import Settings
from .devices import display_item, get_device_state, list_devices, set_assignment
from .groups import list_groups, part
from .storage import _read_json, write_json


def _runtime(settings: Settings) -> dict:
    runtime = _read_json(settings.data_dir / "rule-runtime.json", {})
    return runtime if isinstance(runtime, dict) else {}


def _belonging(settings: Settings) -> list[tuple[dict, dict]]:
    """Every screen with what belongs on it: what it goes back to when something is on it for a while."""
    overrides = _runtime(settings).get("overrides") or {}
    rows = [(device, overrides.get(device["id"])) for device in list_devices(settings)]
    return [
        (device, (active["assignment"] if active else device["assignment"]) or {}) for device, active in rows
    ]


def _give(settings: Settings, device: dict, assignment: dict) -> None:
    runtime = _runtime(settings)
    active = (runtime.get("overrides") or {}).get(device["id"])
    if active:  # it comes back later, and then as the right part
        active["assignment"] = assignment
        write_json(settings.data_dir / "rule-runtime.json", runtime)
        return
    set_assignment(settings, device["id"], assignment)
    shown = (get_device_state(settings, device["id"]).get("current_item") or {}).get("id")
    design = _read_json(settings.data_dir / "designs" / str(shown) / "design.json", None)
    if design:
        display_item(settings, device["id"], design, slice_info=assignment.get("slice"), redraw=True)


def settle(settings: Settings) -> None:
    """Give every screen the part its group says it has. A screen that left its group shows the whole picture."""
    groups = {id_: group for group in list_groups(settings) for id_ in group["device_ids"]}
    for device, assignment in _belonging(settings):
        mine = assignment.get("slice")
        if not mine or not mine.get("group") or device.get("removing"):
            continue
        group = groups.get(device["id"])
        right = part(group, device["id"]) if group and group["id"] == mine["group"] else None
        if right != mine:
            _give(settings, device, {**assignment, "slice": right})


def shown_together(settings: Settings, group: dict) -> dict | None:
    """What the screens of this group show as one picture, without the part of each; None when they do not."""
    for _, assignment in _belonging(settings):
        if (assignment.get("slice") or {}).get("group") == group["id"]:
            return {key: value for key, value in assignment.items() if key != "slice"}
    return None
