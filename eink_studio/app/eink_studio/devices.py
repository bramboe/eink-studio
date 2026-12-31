"""Persistent simulated screen inventory and assignment rendering."""

from __future__ import annotations

import uuid
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
from PIL import Image

from . import activity, child_lock, insights, low_battery, photo16, wifi_frames
from .config import Settings
from .storage import _read_json as _read, write_json as _write, transaction
from .panels import DEFAULT_PANEL, ORIENTATIONS, PANELS, design_render, design_slice, panel_for, screen_photo
from .render import item_colour_style

_SEED = (
    ("simulator", "Living room", "black", 0),
    ("simulator-white", "Kitchen", "white", 1),
    ("simulator-blue", "Bedroom", "blue", 2),
    ("simulator-red", "Office", "red", 3),
)

# The check-in intervals a screen can have; checkinChoices in ui/api.js offers the same ones.
CHECKIN_MINUTES = (*range(5, 61, 5), 180)


def _device_file(settings: Settings) -> Path:
    return settings.data_dir / "devices.json"


def initial_settings(settings: Settings) -> dict:
    return {
        "version": 1,
        "checkin_minutes": 30,
        "connection": "ble",
        "night": None,
        "quiet": {"from": None, "to": None},
        "wake_on_motion": False,
        "led": "on_press",
        "rotate_180": False,
        "orientation": "landscape",
        "photo16": False,
        "child_lock": False,
        "button": {
            "single": {"action": "next_item"},
            "double": {"action": "show_status"},
            "long": {"action": "send_to_ha" if settings.is_ha_app else "none"},
        },
    }


def default_preferences(settings: Settings) -> dict:
    defaults = initial_settings(settings)
    return _read(
        settings.data_dir / "new-screens.json",
        {k: defaults[k] for k in ("button", "checkin_minutes", "connection")},
    )


@transaction("devices.json")
def update_device(settings: Settings, device_id: str, values: dict) -> dict:
    inventory = _load_inventory(settings)
    item = next((row for row in inventory if row["id"] == device_id), None)
    if item is None:
        raise HTTPException(404, "Screen not found")
    item.update(values)
    _write(_device_file(settings), inventory)
    return item


@transaction("devices.json")
def reorder_devices(settings: Settings, ids: list) -> None:
    inventory = _load_inventory(settings)
    if (
        any(not isinstance(key, str) for key in ids)
        or len(ids) != len(inventory)
        or set(ids) != {item["id"] for item in inventory}
    ):
        raise HTTPException(422, "Include every screen exactly once")
    for item in inventory:
        item["order"] = ids.index(item["id"])
    _write(_device_file(settings), inventory)


_SERIAL_COLOURS = {"N": "black", "W": "white", "B": "blue", "R": "red"}


def colour_from_serial(serial: str | None) -> str | None:
    """Stock serials are D and a digit (D2 and D6 are seen), a 4-character unit id and the case colour
    (N/W/B/R), reference/device.md §9."""
    value = (serial or "").strip().upper()
    if re.fullmatch(r"D[0-9][0-9A-Z]{4}[NWBR]", value):
        return _SERIAL_COLOURS[value[-1]]
    return None


_COLOUR_FILE = "frame-colours.json"


def remember_colour(settings: Settings, address: str, colour: str | None) -> None:
    """Which colour the case of this frame has. Kept after it is removed: the case stays as it is."""
    if colour in _SERIAL_COLOURS.values() and frame_colour(settings, address) != colour:
        _save_colour(settings, address, colour)


@transaction(_COLOUR_FILE)
def _save_colour(settings: Settings, address: str, colour: str) -> None:
    path = settings.data_dir / _COLOUR_FILE
    _write(path, {**_read(path, {}), address.upper(): colour})


def frame_colour(settings: Settings, address: str) -> str | None:
    return _read(settings.data_dir / _COLOUR_FILE, {}).get(address.upper())


def frame_name(settings: Settings, address: str) -> str:
    """What a frame is called until it gets a name: picpak-red-FE:3A, or picpak-FE:3A without a known colour.

    The router shows the same name, as picpak-red-fe3a: a colon is not allowed there (frame_name.c)."""
    colour = frame_colour(settings, address)
    return "-".join(part for part in ("picpak", colour, address.upper()[-5:]) if part)


def frame_slot(settings: Settings, address: str) -> int | None:
    """The image slot this app wrote on a real frame before; its other slots hold the owner's photos."""
    slot = _read(settings.data_dir / "frame-slots.json", {}).get(address)
    return slot if type(slot) is int else None


@transaction("frame-slots.json")
def remember_frame_slot(settings: Settings, address: str, slot: int) -> None:
    path = settings.data_dir / "frame-slots.json"
    _write(path, {**_read(path, {}), address: slot})


@transaction("devices.json")
def remove_device(settings: Settings, device_id: str) -> None:
    inventory = _load_inventory(settings)
    _write(_device_file(settings), [item for item in inventory if item["id"] != device_id])
    insights.forget_screen(settings, device_id)


@transaction("devices.json")
def update_settings(settings: Settings, device_id: str, values: dict) -> dict:
    device = get_device(settings, device_id)
    current = device["settings"]
    if values.get("version") != current["version"]:
        raise HTTPException(409, "Screen settings changed. Reopen this screen and try again.")
    if (
        set(values) != set(current)
        or type(values["checkin_minutes"]) is not int
        or values["checkin_minutes"] not in CHECKIN_MINUTES
        or values["connection"] not in panel_for(device)["connections"]
        or values["led"] not in ("on_press", "off")
        or any(
            type(values[key]) is not bool for key in ("wake_on_motion", "rotate_180", "photo16", "child_lock")
        )
        or values["orientation"] not in ORIENTATIONS
    ):
        raise HTTPException(422, "Invalid screen settings")
    for key in ("quiet", "night"):
        window = values[key]
        if key == "night" and window is None:
            continue
        if key == "quiet" and window == {"from": None, "to": None}:
            continue
        if (
            not isinstance(window, dict)
            or set(window) != {"from", "to"}
            or any(
                not isinstance(t, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t)
                for t in window.values()
            )
            or window["from"] == window["to"]
        ):
            raise HTTPException(422, "Choose a start and end time")
    if values == current:
        return device
    activity.record(
        settings,
        device_id,
        "settings",
        changes={
            key: value for key, value in values.items() if key != "version" and current.get(key) != value
        },
    )
    insights.edited(settings, "screens", device_id)
    values = {**values, "version": current["version"] + 1}
    now = datetime.now(timezone.utc)
    due = device.get("next_checkin") or (now + timedelta(minutes=current["checkin_minutes"])).isoformat()
    return update_device(
        settings,
        device_id,
        {
            "settings": values,
            "applied_settings": device.get("applied_settings", current),
            "next_checkin": due,
            "pending": [{"kind": "settings", "since": now.isoformat()}],
        },
    )


def _count_checkin(settings: Settings, device: dict) -> None:
    on_panel = None
    if wifi_frames.is_wifi_frame(device):
        state = _read(_state_dir(settings, device["id"]) / "state.json", None) or {}
        has_it = state.get("updated_at") is not None and state["updated_at"] == device.get("sent_state")
        item = state.get("current_item") or {}
        on_panel = {"item": item.get("id"), "reason": state.get("reason")} if has_it else {}
    interval = timedelta(minutes=(device.get("applied_settings") or device["settings"])["checkin_minutes"])
    insights.checked_in(settings, device, interval, on_panel)


@transaction("devices.json")
def checkin(settings: Settings, device_id: str) -> dict:
    device = get_device(settings, device_id)
    if device.get("removing"):
        # Removal with "Clear the screen": the frame gets its blank image now, then it is gone.
        clear_display(settings, device_id)
        remove_device(settings, device_id)
        shutil.rmtree(_state_dir(settings, device_id), ignore_errors=True)
        return {**device, "removed": True}
    activity.record(settings, device_id, "checkin")
    _count_checkin(settings, device)
    return update_device(
        settings,
        device_id,
        {
            "applied_settings_version": device["settings"]["version"],
            "applied_settings": device["settings"],
            "pending": [],
            "next_checkin": None,
            "last_seen": datetime.now(timezone.utc).isoformat(),
        },
    )


@transaction("devices.json")
def _load_inventory(settings: Settings) -> list[dict]:
    path = _device_file(settings)
    devices = _read(path, None)
    if devices is None and not path.exists():
        devices = [
            {
                "id": key,
                "name": name,
                "case_color": colour,
                "order": order,
                "kind": "simulator",
                "assignment": None,
            }
            for key, name, colour, order in _SEED
        ]
        _write(path, devices)
    if not isinstance(devices, list):
        raise HTTPException(500, "Could not read the screen inventory")
    for item in devices:
        item.setdefault("settings", initial_settings(settings))
        item["settings"].setdefault("orientation", "landscape")
        item["settings"].setdefault("photo16", False)
        item["settings"].setdefault("child_lock", False)
        item.setdefault("applied_settings_version", item["settings"]["version"])
        item.setdefault("firmware", {"mode": "simulator", "version": None})
        item.setdefault("area_id", None)
        item.setdefault("panel", DEFAULT_PANEL)
    return devices


def get_device(settings: Settings, device_id: str) -> dict:
    device = next((item for item in _load_inventory(settings) if item.get("id") == device_id), None)
    if device is None:
        raise HTTPException(404, "Screen not found")
    return device


def _state_dir(settings: Settings, device_id: str) -> Path:
    return settings.data_dir / "devices" / device_id


def _goes_on(device: dict) -> dict | None:
    """How long a frame can go on with its playlist without the app, see ahead.py. The turns themselves stay out of
    the list of screens, which is asked for all the time."""
    mine = device.get("ahead")
    if not mine or not mine["turns"]:
        return None
    return {"images": len({turn["image"] for turn in mine["turns"]}), "last": mine["turns"][-1]["at"]}


def list_devices(settings: Settings) -> list[dict]:
    result = []
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    for device in sorted(_load_inventory(settings), key=lambda item: int(item.get("order", 0))):
        due = device.get("next_checkin")
        night = (device.get("applied_settings") or device["settings"])["night"]
        local_time = datetime.now().strftime("%H:%M")
        sleeping = False
        if night:
            start, end = night["from"], night["to"]
            sleeping = start <= local_time < end if start < end else local_time >= start or local_time < end
        wifi = wifi_frames.is_wifi_frame(device)  # checks in by itself, the others are played along
        late = timedelta(minutes=2 * device["settings"]["checkin_minutes"])
        overdue = bool(wifi and due) and datetime.fromisoformat(due) + late < datetime.now(timezone.utc)
        if due and not wifi and not sleeping and datetime.fromisoformat(due) <= datetime.now(timezone.utc):
            device = checkin(settings, device["id"])
            if device.get("removed"):
                continue
        folder = _state_dir(settings, device["id"])
        state = _read(folder / "state.json", None)
        if state is None and device["id"] == "simulator":
            state = device.get("legacy_state") or _read(settings.data_dir / "simulator" / "state.json", None)
        state = state if isinstance(state, dict) else {}
        result.append(
            {
                **device,
                "id": device["id"],
                "name": device["name"],
                "case_color": device["case_color"],
                "order": device["order"],
                "kind": device.get("kind", "simulator"),
                "assignment": device.get("assignment"),
                "available": not overdue,
                "status": "ok",
                "state": state.get("state", "idle"),
                "current_item": state.get("current_item"),
                "current_design": state.get("current_design"),
                "shown_item": state.get("shown_item"),
                "updated_at": state.get("updated_at"),
                "battery_percent": device.get("battery_percent"),
                "needs_send": bool(device.get("ble_address"))
                and state.get("updated_at") is not None
                and state["updated_at"] != device.get("sent_state"),
                "rssi": device.get("rssi") if wifi else None,
                "waiting_for_checkin": wifi
                and state.get("updated_at") is not None
                and state["updated_at"] != device.get("sent_state"),
                "charging": device.get("charging"),
                "ahead": _goes_on(device),
                "photo16_shown": photo16.on_preview(settings, device),
                "child_lock_shown": child_lock.shown(device),
                "battery_low_shown": low_battery.shown(device),
                "last_seen": device.get("last_seen") or state.get("updated_at"),
                "expected_checkin_seconds": device["settings"]["checkin_minutes"] * 60,
                "pending": device.get("pending", []),
                "activity_today": activity.count_since(settings, device["id"], midnight),
            }
        )
    return result


def get_device_state(settings: Settings, device_id: str) -> dict:
    device = get_device(settings, device_id)
    state = _read(_state_dir(settings, device_id) / "state.json", None)
    if not isinstance(state, dict) and device_id == "simulator":
        state = device.get("legacy_state") or _read(settings.data_dir / "simulator" / "state.json", None)
    return state if isinstance(state, dict) else {"state": "idle", "current_item": None, "updated_at": None}


@transaction("devices.json")
def set_assignment(settings: Settings, device_id: str, assignment: dict | None) -> dict:
    inventory = _load_inventory(settings)
    device = next((item for item in inventory if item.get("id") == device_id), None)
    if device is None:
        raise HTTPException(404, "Screen not found")
    device["assignment"] = assignment
    _write(_device_file(settings), inventory)
    return device


@transaction("devices.json")
def set_assignments(settings: Settings, device_ids: list[str], assignment: dict | None) -> list[dict]:
    inventory = _load_inventory(settings)
    known = {item.get("id") for item in inventory}
    if not device_ids or any(device_id not in known for device_id in device_ids):
        raise HTTPException(422, "Choose one or more available screens")
    selected = set(device_ids)
    for device in inventory:
        if device["id"] in selected:
            device["assignment"] = assignment
    _write(_device_file(settings), inventory)
    return [item for item in inventory if item["id"] in selected]


@transaction("devices.json")
def create_simulated_device(
    settings: Settings,
    name: str,
    case_color: str,
    panel: str = DEFAULT_PANEL,
    orientation: str = "landscape",
) -> dict:
    inventory = _load_inventory(settings)
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
        raise HTTPException(422, "Enter a screen name of up to 60 characters")
    if panel not in PANELS:
        raise HTTPException(422, "Choose a kind of screen")
    if orientation not in ORIENTATIONS:
        raise HTTPException(422, "Choose landscape or portrait")
    if not PANELS[panel]["case_colours"]:
        case_color = "black"
    if case_color not in {"black", "white", "blue", "red"}:
        raise HTTPException(422, "Choose one of the four PicPak case colours")
    item = {
        "id": f"simulator-{uuid.uuid4().hex[:12]}",
        "name": name.strip(),
        "case_color": case_color,
        "order": max((int(device.get("order", 0)) for device in inventory), default=-1) + 1,
        "kind": "simulator",
        "assignment": None,
        "panel": panel,
    }
    screen_settings = {
        **initial_settings(settings),
        **default_preferences(settings),
        "orientation": orientation,
    }
    if screen_settings["connection"] not in PANELS[panel]["connections"]:
        screen_settings["connection"] = PANELS[panel]["connections"][0]
    if not PANELS[panel]["button"]:
        screen_settings["button"] = {gesture: {"action": "none"} for gesture in screen_settings["button"]}
    item.update(
        settings=screen_settings,
        firmware={"mode": "simulator", "version": None},
        applied_settings_version=1,
        area_id=None,
    )
    inventory.append(item)
    _write(_device_file(settings), inventory)
    activity.record(settings, item["id"], "added")
    return item


def display_item(
    settings: Settings,
    device_id: str,
    design: dict,
    *,
    assignment: dict | None = None,
    slice_info: dict | None = None,
    via: dict | None = None,
    redraw: bool = False,
) -> dict:
    """Render a fixed item (or one of its vertical slices) onto one screen, for that screen's panel.

    `via` says why, for the screen's activity; without it, it follows from the assignment. With `redraw` the item
    was there already and only looks different, so it stays there for the reason it came."""
    device = get_device(settings, device_id)
    panel = panel_for(device)
    orientation = device["settings"].get("orientation", "landscape")
    design_root = settings.data_dir / "designs" / design["id"]
    if not (design_root / "frame.bin").is_file() or not (design_root / "preview.png").is_file():
        raise HTTPException(404, "Rendered item files are missing")

    own = None if slice_info else screen_photo(design_root, design, device_id)
    # The framing in the editor belongs to the item's shared photo.
    rendered = design_render(
        own or design_root, {**design, "crop": {}} if own else design, panel, orientation
    )
    frame, preview = rendered.frame, rendered.preview
    if slice_info:
        try:
            index, count = int(slice_info["index"]), int(slice_info["count"])
        except (KeyError, TypeError, ValueError) as err:
            raise HTTPException(422, "Invalid split assignment") from err
        if count < 2 or count > 4 or index < 0 or index >= count:
            raise HTTPException(422, "Split count must be 2–4 and the slice index must be valid")
        classic = item_colour_style(design) == "classic"
        if panel["id"] == DEFAULT_PANEL and orientation == "landscape" and classic:
            # The PicPak keeps slicing its own 400×300 picture, as before.
            from .render import fit_image, render_flat, render_rgb

            source_path = design_root / "source.png"
            source = Image.open(
                source_path if source_path.is_file() else design_root / "preview.png"
            ).convert("RGB")
            left, right = source.width * index // count, source.width * (index + 1) // count
            sliced = source.crop((left, 0, right, source.height)).resize(
                source.size, Image.Resampling.LANCZOS
            )
            flat = design.get("type") not in {"photo"}
            result = (render_flat if flat else render_rgb)(fit_image(sliced).tobytes())
            frame, preview = result.frame, result.preview_png()
        else:
            sliced = design_slice(design_root, design, panel, index, count, orientation)
            frame, preview = sliced.frame, sliced.preview

    folder = _state_dir(settings, device_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "frame.bin").write_bytes(frame)
    (folder / "preview.png").write_bytes(preview)
    item = {"id": design["id"], "name": design["name"], "type": design.get("type", "photo")}
    if via is None:
        via = {
            key: (assignment or {})[key] for key in ("rule_id", "playlist_id") if (assignment or {}).get(key)
        }
        via = {"rule_id": via["rule_id"]} if "rule_id" in via else via
    before = _read(folder / "state.json", None) or {}
    was = (before.get("current_item") or {}).get("id")
    reason = insights.reason_for(via, assignment or device.get("assignment"))
    if redraw and was == item["id"] and before.get("reason"):
        reason = before["reason"]
    state = {
        "state": "displaying",
        "current_item": item,
        "current_design": {"id": item["id"], "name": item["name"]},
        "shown_item": item,
        "slice": slice_info,
        "reason": reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(folder / "state.json", state)
    photo16.prepare(settings, device)
    if was and was != item["id"]:
        insights.passed(settings, device_id, was, before.get("reason") or {})
    if not device.get("ble_address") and not wifi_frames.is_wifi_frame(device):
        insights.refreshed(settings, device_id, item["id"], reason)  # a simulated panel has it at once
    activity.record(
        settings,
        device_id,
        "shown",
        item={"id": item["id"], "name": item["name"]},
        via=via,
        **({"slice": slice_info} if slice_info else {}),
    )
    if device_id == "simulator":
        legacy = settings.data_dir / "simulator"
        legacy.mkdir(parents=True, exist_ok=True)
        (legacy / "frame.bin").write_bytes(frame)
        (legacy / "preview.png").write_bytes(preview)
        _write(legacy / "state.json", state)
    if assignment is not None:
        set_assignment(settings, device_id, assignment)
    return {**get_device(settings, device_id), **state, "available": True, "status": "ok"}


def count_delivery(settings: Settings, device_id: str, shown: str | None) -> None:
    """A real frame has a new picture; `shown` is the state of the screen it belongs to (see `sent_state`)."""
    state = _read(_state_dir(settings, device_id) / "state.json", None) or {}
    mine = shown is not None and shown == state.get("updated_at")
    item = (state.get("current_item") or {}).get("id") if mine else None
    insights.refreshed(settings, device_id, item, state.get("reason") if item else None)


def clear_display(settings: Settings, device_id: str) -> None:
    """Restore the blank local display, including the legacy simulator view."""
    device = get_device(settings, device_id)
    paths = [_state_dir(settings, device_id)]
    if device_id == "simulator":
        paths.append(settings.data_dir / "simulator")
    for folder in paths:
        for name in ("frame.bin", "preview.png"):
            (folder / name).unlink(missing_ok=True)
        _write(folder / "state.json", {"current_item": None, "state": "idle"})
    photo16.forget(settings, device)
    activity.record(settings, device_id, "cleared")
    if not device.get("ble_address") and not wifi_frames.is_wifi_frame(device):
        insights.refreshed(settings, device_id, None, None)


def image_path(settings: Settings, device_id: str, filename: str) -> Path:
    get_device(settings, device_id)
    path = _state_dir(settings, device_id) / filename
    if not path.is_file() and device_id == "simulator":
        legacy = settings.data_dir / "simulator" / filename
        if legacy.is_file():
            return legacy
    return path
