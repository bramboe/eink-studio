from __future__ import annotations
from .storage import write_json

import io
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageOps

from .config import Settings
from .panels import DEFAULT_PANEL, PANELS, default_colour_style, photo_picture
from .render import HEIGHT, WIDTH, fit_image, render_flat, render_rgb
from .render.templates import TEMPLATE_SPECS
from .devices import (
    display_item,
    list_devices as get_devices,
)


UI_DIR = Path(__file__).parent / "ui"
MAX_UPLOAD = 20 * 1024 * 1024
DESIGN_ID = re.compile(r"^[0-9a-f]{32}$")


def _design_path(settings: Settings, design_id: str) -> Path:
    if not DESIGN_ID.fullmatch(design_id):
        raise HTTPException(404, "Design not found")
    return settings.data_dir / "designs" / design_id


def _read_design(path: Path) -> dict:
    try:
        return json.loads((path / "design.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise HTTPException(404, "Design not found") from err


def _simulator_state(settings: Settings) -> dict:
    """Backward-compatible simulator status used by older API callers."""
    return next(item for item in get_devices(settings) if item["id"] == "simulator")


def photo_pair(data: bytes) -> tuple[Image.Image, Image.Image]:
    """A photo as the library's 400×300 picture, and as an original kept whole (not cropped, so a landscape
    and a portrait screen can each take their own crop) and large enough for the biggest panel: the longest
    side up to 2400, never enlarged beyond the photo itself."""
    image = Image.open(io.BytesIO(data))
    image.load()
    whole = fit_image(image, size=ImageOps.exif_transpose(image).size)
    whole.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
    return fit_image(image), whole


def _parse_values(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
    except ValueError as err:
        raise HTTPException(422, "Template values must be valid JSON") from err
    if not isinstance(value, dict):
        raise HTTPException(422, "Template values must be a JSON object")
    if len(value) > 30 or any(
        not isinstance(key, str)
        or not isinstance(item, (str, int, float, bool, type(None)))
        or len(str(item))
        > {"objects": 200_000, "content": 40_000, "rooms": 6000, "readings": 4000}.get(key, 1000)
        for key, item in value.items()
    ):
        raise HTTPException(422, "Template values contain oversized or invalid fields")
    return value


def _parse_source_refresh(raw: str, template_id: str) -> dict | None:
    try:
        value = json.loads(raw or "{}")
    except ValueError as err:
        raise HTTPException(422, "Refresh settings must be valid JSON") from err
    if not isinstance(value, dict):
        raise HTTPException(422, "Refresh settings must be a JSON object")
    enabled = value.get("enabled", False)
    if not isinstance(enabled, bool):
        raise HTTPException(422, "enabled must be true or false")
    if not enabled:
        return None
    template = next((item for item in TEMPLATE_SPECS if item["id"] == template_id), None)
    if not template or not template.get("live"):
        raise HTTPException(422, "Automatic refresh is not available for this item type")
    raw_interval = value.get("interval_minutes", 60)
    if isinstance(raw_interval, bool) or not (
        isinstance(raw_interval, int) or isinstance(raw_interval, str) and re.fullmatch(r"\d+", raw_interval)
    ):
        raise HTTPException(422, "Refresh interval must be a number")
    interval = int(raw_interval)
    if not 15 <= interval <= 1440:
        raise HTTPException(422, "Refresh interval must be between 15 minutes and 24 hours")
    refresh = {"enabled": True, "interval_minutes": interval}
    selected = False
    keys = (
        ("weather_entity", "weather"),
        ("calendar_entity", "calendar"),
        ("sensor_entity", "sensor"),
        ("todo_entity", "todo"),
    )
    for key, domain in keys:
        entity_id = value.get(key)
        if entity_id in (None, ""):
            refresh[key] = None
        elif isinstance(entity_id, str) and re.fullmatch(
            r"(?:sensor|binary_sensor)\.[a-z0-9_]+" if domain == "sensor" else rf"{domain}\.[a-z0-9_]+",
            entity_id,
        ):
            refresh[key] = entity_id
            selected = True
        else:
            raise HTTPException(422, f"Invalid {domain} entity for automatic refresh")
    ics = value.get("ics", False)
    if not isinstance(ics, bool):
        raise HTTPException(422, "ics must be true or false")
    if ics and refresh["calendar_entity"]:
        raise HTTPException(422, "Choose one calendar source: Home Assistant calendar or ICS feed")
    refresh["ics"] = ics
    selected |= ics
    if value.get("rain", False) is not False:  # the rain radar, for a weather item without a weather service
        if value["rain"] is not True or template_id != "weather":
            raise HTTPException(422, "Only a weather item can follow the rain")
        refresh["rain"] = selected = True
    if value.get("rooms", False) is not False:  # the item itself says which sensors, one per room
        if value["rooms"] is not True or template_id != "rooms":
            raise HTTPException(422, "Only an item with room temperatures can follow rooms")
        refresh["rooms"] = selected = True
    note = value.get("obsidian")
    if note not in (None, ""):
        if template_id not in ("obsidian", "weekly_menu") or not isinstance(note, str) or len(note) > 500:
            raise HTTPException(422, "Choose a screen note from your vault")
        refresh["obsidian"] = note
        selected = True
    if not selected:
        raise HTTPException(422, "Choose at least one data source for automatic refresh")
    return refresh


def _store_design(
    settings: Settings,
    name: str,
    result,
    *,
    source_filename: str | None = None,
    template_id: str | None = None,
    template_values: dict | None = None,
    source_refresh: dict | None = None,
    source_image: Image.Image | None = None,
    original_image: Image.Image | None = None,
    design_type: str | None = None,
    adjust: dict | None = None,
) -> dict:
    type_by_template = {item["id"]: item.get("type", "photo") for item in TEMPLATE_SPECS}
    resolved_type = design_type or type_by_template.get(template_id or "", "photo")
    style = default_colour_style(settings)
    if source_image is not None and (result is None or style != "classic"):
        # The callers render the classic way; a new item starts in the chosen style.
        renderer = render_rgb if resolved_type == "photo" else render_flat
        picture = fit_image(source_image)
        if original_image is not None and template_id in (None, "photo"):
            colours = PANELS[DEFAULT_PANEL]["colours"]
            picture = photo_picture(
                original_image, "landscape", {"adjust": adjust}, (WIDTH, HEIGHT), colours, style
            )
        result = renderer(picture.tobytes(), style)
    design_id = uuid.uuid4().hex
    root = settings.data_dir / "designs" / design_id
    root.mkdir(parents=True, exist_ok=False)
    (root / "frame.bin").write_bytes(result.frame)
    (root / "preview.png").write_bytes(result.preview_png())
    if source_image is not None:
        source_image.convert("RGB").save(root / "source.png", format="PNG", optimize=True)
    if original_image is not None:
        original_image.convert("RGB").save(root / "original.png", format="PNG", optimize=True)
    normalized_adjust = adjust or {"brightness": 0, "contrast": 0}
    metadata = {
        "id": design_id,
        "name": name,
        "source_filename": Path(source_filename).name[:255] if source_filename else None,
        "template": template_id,
        "template_values": template_values,
        "type": resolved_type,
        "config": template_values or {},
        "adjust": normalized_adjust,
        "source_refresh": source_refresh,
        "width": WIDTH,
        "height": HEIGHT,
        "frame_bytes": len(result.frame),
        "colour_style": style,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    write_json(root / "design.json", metadata)
    return metadata


def _save_simulator_state(settings: Settings, design: dict) -> dict:
    """Persist the active design and byte stream for the software device."""
    return display_item(
        settings,
        "simulator",
        design,
        assignment={"type": "item", "item_id": design["id"], "slice": None},
    )


def _save_drawing_canvas(folder: Path, data: bytes) -> None:
    """A drawing's sharp working copy (at most 1200×900), so it can be edited again without blur."""
    image = Image.open(io.BytesIO(data)).convert("RGB")
    image.thumbnail((1200, 900), Image.Resampling.LANCZOS)
    image.save(folder / "drawing.png", format="PNG", optimize=True)
