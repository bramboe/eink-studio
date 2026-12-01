"""Persistent simulated screen inventory and assignment rendering."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from PIL import Image

from .config import Settings
from .render import fit_image, render_flat, render_rgb

_SEED = (
    ("simulator", "Living room", "black", 0),
    ("simulator-white", "Kitchen", "white", 1),
    ("simulator-blue", "Bedroom", "blue", 2),
    ("simulator-red", "Office", "red", 3),
)


def _read(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _device_file(settings: Settings) -> Path:
    return settings.data_dir / "devices.json"


def _load_inventory(settings: Settings) -> list[dict]:
    path = _device_file(settings)
    devices = _read(path, None)
    if not isinstance(devices, list) or not devices:
        devices = [{
            "id": device_id, "name": name, "case_color": color, "order": order,
            "kind": "simulator", "assignment": None,
        } for device_id, name, color, order in _SEED]
        legacy = _read(settings.data_dir / "simulator" / "state.json", None)
        if isinstance(legacy, dict):
            devices[0]["legacy_state"] = legacy
        _write(path, devices)
    else:
        present = {item.get("id") for item in devices if isinstance(item, dict)}
        changed = False
        for device_id, name, color, order in _SEED:
            if device_id not in present:
                devices.append({"id": device_id, "name": name, "case_color": color, "order": order,
                                "kind": "simulator", "assignment": None})
                changed = True
        for item in devices:
            if isinstance(item, dict):
                item.setdefault("kind", "simulator")
                item.setdefault("assignment", None)
                item.setdefault("case_color", "black")
                item.setdefault("order", 0)
        if changed:
            _write(path, devices)
    return devices


def get_device(settings: Settings, device_id: str) -> dict:
    device = next((item for item in _load_inventory(settings) if item.get("id") == device_id), None)
    if device is None:
        raise HTTPException(404, "Screen not found")
    return device


def _state_dir(settings: Settings, device_id: str) -> Path:
    return settings.data_dir / "devices" / device_id


def list_devices(settings: Settings) -> list[dict]:
    result = []
    for device in sorted(_load_inventory(settings), key=lambda item: int(item.get("order", 0))):
        folder = _state_dir(settings, device["id"])
        state = _read(folder / "state.json", None)
        if state is None and device["id"] == "simulator":
            state = device.get("legacy_state") or _read(settings.data_dir / "simulator" / "state.json", None)
        state = state if isinstance(state, dict) else {}
        result.append({
            "id": device["id"], "name": device["name"], "case_color": device["case_color"],
            "order": device["order"], "kind": device.get("kind", "simulator"),
            "assignment": device.get("assignment"), "available": True,
            "status": "ok", "state": state.get("state", "idle"),
            "current_item": state.get("current_item"),
            "current_design": state.get("current_design"),
            "shown_item": state.get("shown_item"),
            "updated_at": state.get("updated_at"), "battery_percent": None,
            "charging": None, "last_seen": state.get("updated_at"),
            "expected_checkin_seconds": None, "pending": [],
        })
    return result


def get_device_state(settings: Settings, device_id: str) -> dict:
    device = get_device(settings, device_id)
    state = _read(_state_dir(settings, device_id) / "state.json", None)
    if not isinstance(state, dict) and device_id == "simulator":
        state = device.get("legacy_state") or _read(settings.data_dir / "simulator" / "state.json", None)
    return state if isinstance(state, dict) else {"state": "idle", "current_item": None, "updated_at": None}


def set_assignment(settings: Settings, device_id: str, assignment: dict | None) -> dict:
    inventory = _load_inventory(settings)
    device = next((item for item in inventory if item.get("id") == device_id), None)
    if device is None:
        raise HTTPException(404, "Screen not found")
    device["assignment"] = assignment
    _write(_device_file(settings), inventory)
    return device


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


def create_simulated_device(settings: Settings, name: str, case_color: str) -> dict:
    inventory = _load_inventory(settings)
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
        raise HTTPException(422, "Enter a screen name of up to 60 characters")
    if case_color not in {"black", "white", "blue", "red"}:
        raise HTTPException(422, "Choose one of the four PicPak case colours")
    item = {
        "id": f"simulator-{uuid.uuid4().hex[:12]}", "name": name.strip(),
        "case_color": case_color, "order": max((int(device.get("order", 0)) for device in inventory), default=-1) + 1,
        "kind": "simulator", "assignment": None,
    }
    inventory.append(item)
    _write(_device_file(settings), inventory)
    return item


def display_item(
    settings: Settings,
    device_id: str,
    design: dict,
    *,
    assignment: dict | None = None,
    slice_info: dict | None = None,
) -> dict:
    """Render a fixed item (or one of its vertical slices) onto one simulator."""
    get_device(settings, device_id)
    design_root = settings.data_dir / "designs" / design["id"]
    frame_path = design_root / "frame.bin"
    preview_path = design_root / "preview.png"
    if not frame_path.is_file() or not preview_path.is_file():
        raise HTTPException(404, "Rendered item files are missing")

    frame, preview = frame_path.read_bytes(), preview_path.read_bytes()
    if slice_info:
        try:
            index, count = int(slice_info["index"]), int(slice_info["count"])
        except (KeyError, TypeError, ValueError) as err:
            raise HTTPException(422, "Invalid split assignment") from err
        if count < 2 or count > 4 or index < 0 or index >= count:
            raise HTTPException(422, "Split count must be 2–4 and the slice index must be valid")
        source_path = design_root / "source.png"
        if source_path.is_file():
            source = Image.open(source_path).convert("RGB")
        else:
            source = Image.open(preview_path).convert("RGB")
        left, right = source.width * index // count, source.width * (index + 1) // count
        sliced = source.crop((left, 0, right, source.height)).resize((source.width, source.height), Image.Resampling.LANCZOS)
        flat = design.get("type") not in {"photo"}
        result = (render_flat if flat else render_rgb)(fit_image(sliced).tobytes())
        frame, preview = result.frame, result.preview_png()

    folder = _state_dir(settings, device_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "frame.bin").write_bytes(frame)
    (folder / "preview.png").write_bytes(preview)
    item = {"id": design["id"], "name": design["name"], "type": design.get("type", "photo")}
    state = {
        "state": "displaying", "current_item": item,
        "current_design": {"id": item["id"], "name": item["name"]},
        "shown_item": item, "slice": slice_info,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(folder / "state.json", state)
    if device_id == "simulator":
        legacy = settings.data_dir / "simulator"
        legacy.mkdir(parents=True, exist_ok=True)
        (legacy / "frame.bin").write_bytes(frame)
        (legacy / "preview.png").write_bytes(preview)
        _write(legacy / "state.json", state)
    if assignment is not None:
        set_assignment(settings, device_id, assignment)
    return {**get_device(settings, device_id), **state, "available": True, "status": "ok"}


def image_path(settings: Settings, device_id: str, filename: str) -> Path:
    get_device(settings, device_id)
    path = _state_dir(settings, device_id) / filename
    if not path.is_file() and device_id == "simulator":
        legacy = settings.data_dir / "simulator" / filename
        if legacy.is_file():
            return legacy
    return path
