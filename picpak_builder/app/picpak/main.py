"""FastAPI core for PicPak Builder.

Runs behind HA ingress (sidebar panel) or standalone on port 8099.
All UI links are relative so the ingress path works automatically.
"""

from __future__ import annotations

import base64
import io
import asyncio
import json
import logging
import re
import shutil
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageEnhance

from . import __version__
from .config import Settings, load_settings
from .battery import BatteryProfileError, estimate as estimate_battery, validate_profile as validate_battery_profile
from .ha_installer import bundled_version, ensure_integration
from .ics import IcsError, fetch as fetch_ics, load_url as load_ics_url, parse_events as parse_ics_events, save_url as save_ics_url, validate_url as validate_ics_url
from .immich import ImmichError, load_config as load_immich_config, parse_assets, request as immich_request, save_config as save_immich_config
from .render import FRAME_BYTES, HEIGHT, WIDTH, fit_image, render_flat, render_image, render_rgb
from .render.templates import TEMPLATE_SPECS, create_template, font_catalog
from .schedule import (
    _write as _write_schedule,
    delete_playlist,
    delete_rule,
    list_playlists,
    list_rules,
    save_playlist,
    save_rule,
)
from .devices import (
    display_item,
    get_device,
    get_device_state,
    image_path as device_image_path,
    list_devices as get_devices,
    create_simulated_device, default_preferences,
    update_device, update_settings, remove_device, reorder_devices, checkin,
    set_assignment,
    set_assignments,
)

_LOGGER = logging.getLogger(__name__)
UI_DIR = Path(__file__).parent / "ui"
MAX_UPLOAD = 20 * 1024 * 1024
DESIGN_ID = re.compile(r"^[0-9a-f]{32}$")
IMMICH_ASSET_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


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
        or len(str(item)) > (200_000 if key == "objects" else 1000)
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
        isinstance(raw_interval, int)
        or isinstance(raw_interval, str) and re.fullmatch(r"\d+", raw_interval)
    ):
        raise HTTPException(422, "Refresh interval must be a number")
    interval = int(raw_interval)
    if not 15 <= interval <= 1440:
        raise HTTPException(422, "Refresh interval must be between 15 minutes and 24 hours")
    refresh = {"enabled": True, "interval_minutes": interval}
    selected = False
    keys = (("weather_entity", "weather"), ("calendar_entity", "calendar"),
            ("sensor_entity", "sensor"), ("todo_entity", "todo"))
    for key, domain in keys:
        entity_id = value.get(key)
        if entity_id in (None, ""):
            refresh[key] = None
        elif isinstance(entity_id, str) and re.fullmatch(
                r"(?:sensor|binary_sensor)\.[a-z0-9_]+" if domain == "sensor" else rf"{domain}\.[a-z0-9_]+", entity_id):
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
    design_id = uuid.uuid4().hex
    root = settings.data_dir / "designs" / design_id
    root.mkdir(parents=True, exist_ok=False)
    (root / "frame.bin").write_bytes(result.frame)
    (root / "preview.png").write_bytes(result.preview_png())
    if source_image is not None:
        source_image.convert("RGB").save(root / "source.png", format="PNG", optimize=True)
    if original_image is not None:
        original_image.convert("RGB").save(root / "original.png", format="PNG", optimize=True)
    type_by_template = {item["id"]: item.get("type", "photo") for item in TEMPLATE_SPECS}
    resolved_type = design_type or type_by_template.get(template_id or "", "photo")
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
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    (root / "design.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata


def _save_simulator_state(settings: Settings, design: dict) -> dict:
    """Persist the active design and byte stream for the software device."""
    return display_item(
        settings, "simulator", design,
        assignment={"type": "item", "item_id": design["id"], "slice": None},
    )


def _in_quiet_window(now: datetime, start: str | None, end: str | None) -> bool:
    if not start or not end or start == end:
        return False
    current_time = now.timetz().replace(tzinfo=None)
    start_time = time.fromisoformat(start)
    end_time = time.fromisoformat(end)
    return (start_time <= current_time < end_time) if start_time < end_time else (current_time >= start_time or current_time < end_time)


async def _ha_entity_state(settings: Settings, entity_id: str) -> str | None:
    """Read a Home Assistant state through the Supervisor proxy if configured."""
    if not settings.supervisor_token:
        return None

    def fetch() -> str | None:
        request = urllib.request.Request(
            f"http://supervisor/core/api/states/{entity_id}",
            headers={"Authorization": f"Bearer {settings.supervisor_token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                result = json.loads(response.read())
                return result.get("state")
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None

    return await asyncio.to_thread(fetch)


async def _ha_api_get(settings: Settings, endpoint: str, query: dict | None = None):
    """Read one Home Assistant REST endpoint using the Supervisor token."""
    if not settings.supervisor_token:
        raise HTTPException(409, "This data source is available only in Home Assistant app mode")

    def fetch():
        suffix = f"?{urlencode(query)}" if query else ""
        request = urllib.request.Request(
            f"http://supervisor/core/api/{endpoint}{suffix}",
            headers={"Authorization": f"Bearer {settings.supervisor_token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as err:
            raise HTTPException(err.code, "Home Assistant rejected the request") from err
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            raise HTTPException(502, "Home Assistant is temporarily unavailable") from err

    return await asyncio.to_thread(fetch)


async def _ha_api_post(settings: Settings, endpoint: str, payload: dict, *, return_response: bool = False, timeout: int = 10):
    """Call a Home Assistant service through the Supervisor API."""
    if not settings.supervisor_token:
        raise HTTPException(409, "This data source is available only in Home Assistant app mode")

    def fetch():
        suffix = "?return_response" if return_response else ""
        request = urllib.request.Request(
            f"http://supervisor/core/api/{endpoint}{suffix}",
            data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Authorization": f"Bearer {settings.supervisor_token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raise HTTPException(err.code, "Home Assistant rejected the request") from err
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            raise HTTPException(502, "Home Assistant is temporarily unavailable") from err

    return await asyncio.to_thread(fetch)


def _calendar_text(events: list[dict], limit: int = 4) -> str:
    lines = []
    for event in events[:limit]:
        start_data = event.get("start") or {}
        if isinstance(start_data, dict):
            start = start_data.get("dateTime") or start_data.get("date") or ""
        else:
            start = str(start_data)
        try:
            if "T" in start:
                value = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone()
                label = value.strftime("%d-%m %H:%M")
            else:
                value = date.fromisoformat(start)
                label = value.strftime("%d-%m")
        except (ValueError, TypeError):
            label = ""
        summary = str(event.get("summary") or "Event").replace("\n", " ")[:120]
        lines.append(f"{label}  {summary}".strip())
    return "\n".join(lines) or "No events"


_ALERT_CLASSES = {"problem", "smoke", "gas", "moisture", "safety", "carbon_monoxide", "tamper", "heat", "cold"}
_BINARY_WORDS = {
    "door": ("Open", "Closed"), "window": ("Open", "Closed"), "garage_door": ("Open", "Closed"),
    "opening": ("Open", "Closed"), "moisture": ("Wet", "Dry"), "motion": ("Motion", "Clear"),
    "occupancy": ("Occupied", "Clear"), "presence": ("Home", "Away"), "smoke": ("Smoke", "Clear"),
    "gas": ("Gas", "Clear"), "problem": ("Problem", "OK"), "safety": ("Unsafe", "Safe"),
    "lock": ("Unlocked", "Locked"), "battery": ("Low", "Normal"), "plug": ("Plugged in", "Unplugged"),
    "power": ("Power", "No power"), "connectivity": ("Connected", "Disconnected"), "running": ("Running", "Off"),
    "light": ("Light", "Dark"), "vibration": ("Vibration", "Still"), "carbon_monoxide": ("CO detected", "Clear"),
    "tamper": ("Tampered", "OK"), "heat": ("Hot", "Normal"), "cold": ("Cold", "Normal"),
}
_SECONDARY_DEVICE_WORDS = ("door", "window", "deur", "raam", "water", "leak", "lek", "motion", "kettle", "stagg",
                           "cpu", "processor", "chip", "battery", "printer", "nas", "router", "fridge", "freezer")
_SENSOR_PRIORITY = {
    "temperature": 10, "humidity": 8, "carbon_dioxide": 8, "pm25": 7, "power": 6, "energy": 5,
    "illuminance": 4, "pressure": 4, "battery": 2, "door": 6, "window": 6, "moisture": 6,
    "smoke": 6, "problem": 5, "motion": 4, "occupancy": 4,
}


_DEVICE_CLASS_TITLES = {
    "temperature": "Temperature", "humidity": "Humidity", "carbon_dioxide": "CO₂", "pm25": "PM2.5", "power": "Power",
    "energy": "Energy", "illuminance": "Light", "pressure": "Pressure", "battery": "Battery", "door": "Door",
    "window": "Window", "moisture": "Leak", "smoke": "Smoke", "motion": "Motion", "occupancy": "Occupancy",
}


def _short_sensor_name(name: str, area: str, device_class: str) -> str:
    """A panel title from a long HA name: 'Aqara - Temperature - Attic - Bedroom Temperature' in
    'Attic Bedroom' becomes 'Temperature'. Brand and room are dropped; the room goes on the detail line."""
    segments = [part.strip() for part in re.split(r"\s+[-–|:]\s+", name) if part.strip()]
    short = segments[-1] if segments else name
    for word in area.split():
        short = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "", short, flags=re.IGNORECASE)
    short = re.sub(r"(?<!\w)['’]s(?!\w)|(?<!\S)&(?!\S)", "", short)
    short = re.sub(r"\s+", " ", short).strip(" -–·")
    if len(short) < 2:
        short = _DEVICE_CLASS_TITLES.get(device_class, "") or (segments[-1] if segments else name)
    return short[:1].upper() + short[1:]


def _sensor_display(entity: dict) -> dict:
    """Turn a Home Assistant sensor state into what the panel shows."""
    entity_id = str(entity.get("entity_id", ""))
    attrs = entity.get("attributes") or {}
    state = str(entity.get("state", ""))
    device_class = str(attrs.get("device_class") or "")
    unit = str(attrs.get("unit_of_measurement") or "")
    value = state
    if state in {"unavailable", "unknown", ""}:
        value, unit = "—", ""
    elif entity_id.startswith("binary_sensor.") and state in {"on", "off"}:
        on, off = _BINARY_WORDS.get(device_class, ("On", "Off"))
        value, unit = (on if state == "on" else off), ""
    elif device_class == "timestamp":
        try:
            value = datetime.fromisoformat(state.replace("Z", "+00:00")).astimezone().strftime("%d-%m %H:%M")
        except ValueError:
            value = state[:40]
    else:
        try:
            value = ("%.1f" % float(state)).rstrip("0").rstrip(".")
        except ValueError:
            value = state[:40]
    return {
        "entity_id": entity_id, "name": str(attrs.get("friendly_name") or entity_id),
        "value": value, "unit": unit, "device_class": device_class, "state": state,
        "alert": entity_id.startswith("binary_sensor.") and state == "on" and device_class in _ALERT_CLASSES,
    }


async def _ha_template(settings: Settings, template: str) -> str:
    """Render a Home Assistant template and return the text."""
    if not settings.supervisor_token:
        raise HTTPException(409, "This data source is available only in Home Assistant app mode")

    def fetch():
        request = urllib.request.Request(
            "http://supervisor/core/api/template", data=json.dumps({"template": template}).encode("utf-8"), method="POST",
            headers={"Authorization": f"Bearer {settings.supervisor_token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.read().decode("utf-8")

    return await asyncio.to_thread(fetch)


async def _sensor_areas(settings: Settings) -> dict[str, str]:
    """Area name per sensor entity; empty when HA cannot render it."""
    template = (
        "{%- for s in (states.sensor | list) + (states.binary_sensor | list) -%}"
        "{%- set a = area_name(s.entity_id) -%}{%- if a %}{{ s.entity_id }}\t{{ a }}\n{% endif -%}{%- endfor -%}"
    )
    try:
        text = await _ha_template(settings, template)
    except Exception:  # noqa: BLE001 - areas are a nicety
        return {}
    pairs = (line.split("\t", 1) for line in text.splitlines() if "\t" in line)
    return {entity_id.strip(): area.strip() for entity_id, area in pairs}


async def _ranked_sensors(settings: Settings) -> list[dict]:
    """All sensors and binary sensors with display value, unit and area, most useful first."""
    states = await _ha_api_get(settings, "states")
    areas = await _sensor_areas(settings)
    result = []
    for item in states:
        entity_id = item.get("entity_id", "") if isinstance(item, dict) else ""
        if not entity_id.startswith(("sensor.", "binary_sensor.")):
            continue
        shown = _sensor_display(item)
        area = areas.get(entity_id, "")
        score = _SENSOR_PRIORITY.get(shown["device_class"], 0) + (3 if area else 0)
        label = f"{shown['name']} {entity_id}".lower()
        if shown["device_class"] in {"temperature", "humidity"} and any(word in label for word in _SECONDARY_DEVICE_WORDS):
            score -= 6  # a window contact or kettle also reports temperature; prefer real climate sensors
        if any(word in area.lower() for word in ("living", "woonkamer", "lounge")):
            score += 2
        if shown["state"] in {"unavailable", "unknown", ""}:
            score -= 20
        result.append({**shown, "area": area, "score": score})
    result.sort(key=lambda entry: (-entry["score"], entry["name"].lower()))
    return result


_OUTDOOR_WORDS = ("outdoor", "outside", "buiten", "tuin", "garden", "weather", "weer")
_GENERIC_EXAMPLES = (
    ("A note for today", "text", {"text": "Have a lovely day!", "size": "L", "colour_scheme": "black-white"}),
    ("Agenda", "agenda", {"calendar": "Family", "events": "08:15  School run\n12:30  Lunch with Sam\n16:00  Swimming\n19:30  Book club"}),
    ("Shopping list", "reminders", {"list": "Shopping list", "items": "Milk\nEggs\nBread\nCoffee\nApples"}),
    ("Weekly menu", "weekly_menu", {"days": "Pasta pesto\nTomato soup\nTacos\nCurry\nSalad\nPizza\nLeftovers"}),
    ("Front door", "notification", {"title": "Front door is open", "subtitle": "Since 5 minutes"}),
)


def _store_example(settings: Settings, name: str, template_id: str, values: dict, refresh: dict | None) -> dict:
    spec = next(item for item in TEMPLATE_SPECS if item["id"] == template_id)
    image = create_template(template_id, values)
    result = (render_rgb if spec.get("type") == "photo" else render_flat)(image.tobytes())
    return _store_design(settings, name, result, template_id=template_id, template_values=values, source_refresh=refresh,
                         source_image=image, design_type=spec.get("type"))


async def _examples_from_home_assistant(settings: Settings) -> list[tuple[str, str, dict, dict | None]]:
    """Examples built from the user's own Home Assistant: their best sensor, first calendar, shopping list
    and home name. Each source that is missing is simply skipped."""
    now = datetime.now().astimezone()
    examples: list[tuple[str, str, dict, dict | None]] = []

    async def live(template_id: str, values: dict, key: str, entity_id: str, interval: int):
        refresh = _parse_source_refresh(json.dumps({"enabled": True, "interval_minutes": interval, key: entity_id}), template_id)
        return await _live_values(settings, template_id, values, refresh, now, picked=True), refresh

    try:
        config = await _ha_api_get(settings, "config")
        home = str(config.get("location_name") or "").strip()
    except Exception:  # noqa: BLE001 - a greeting is optional
        home = ""
    examples.append((f"Welcome to {home}" if home else "A note for today", "text",
                     {"text": f"Welcome to {home}!" if home else "Have a lovely day!", "size": "L", "colour_scheme": "black-white"}, None))

    try:
        sensors = [entry for entry in await _ranked_sensors(settings) if entry["value"] != "—"]
        best = (next((e for e in sensors if e["device_class"] == "temperature"
                      and any(w in f"{e['name']} {e['area']} {e['entity_id']}".lower() for w in _OUTDOOR_WORDS)), None)
                or next((e for e in sensors if e["device_class"] == "temperature"), None) or (sensors[0] if sensors else None))
        if best:
            values, refresh = await live("sensor", {"alert": "auto"}, "sensor_entity", best["entity_id"], 15)
            examples.append((" · ".join(part for part in (values.get("friendly_name"), values.get("subline")) if part) or best["name"],
                             "sensor", values, refresh))
    except Exception as err:  # noqa: BLE001 - skip this example
        _LOGGER.info("No sensor example: %s", err)

    states = []
    try:
        states = [item for item in await _ha_api_get(settings, "states") if isinstance(item, dict)]
    except Exception as err:  # noqa: BLE001
        _LOGGER.info("Could not read Home Assistant states for examples: %s", err)
    calendars = [item["entity_id"] for item in states if item.get("entity_id", "").startswith("calendar.")]
    todos = [item for item in states if item.get("entity_id", "").startswith("todo.")]
    if calendars:
        try:
            values, refresh = await live("agenda", {"show": "3 days"}, "calendar_entity", calendars[0], 60)
            examples.append((values.get("calendar") or "Agenda", "agenda", values, refresh))
        except Exception as err:  # noqa: BLE001
            _LOGGER.info("No agenda example: %s", err)
    if todos:
        named = lambda *words: next((t["entity_id"] for t in todos if any(  # noqa: E731
            w in f"{t['entity_id']} {(t.get('attributes') or {}).get('friendly_name', '')}".lower() for w in words)), None)
        shopping = named("shopping", "boodschap") or todos[0]["entity_id"]
        try:
            values, refresh = await live("reminders", {}, "todo_entity", shopping, 30)
            examples.append((values.get("list") or "Shopping list", "reminders", values, refresh))
        except Exception as err:  # noqa: BLE001
            _LOGGER.info("No reminders example: %s", err)
        menu = named("menu", "eten", "maaltijd", "meal", "dinner", "recept")
        if menu:
            try:
                values, refresh = await live("weekly_menu", {"source": "Home Assistant todo"}, "todo_entity", menu, 60)
                examples.append(("Weekly menu", "weekly_menu", values, refresh))
            except Exception as err:  # noqa: BLE001
                _LOGGER.info("No menu example: %s", err)
    if not any(template_id == "weekly_menu" for _, template_id, _, _ in examples):
        examples.append(("Weekly menu", "weekly_menu", dict(_GENERIC_EXAMPLES[3][2]), None))
    return examples


async def _add_examples(settings: Settings, *, first_run: bool = False) -> list[dict]:
    """Create example items: from Home Assistant in app mode (falling back to generic ones), generic standalone.

    The items also go into an "Examples" playlist. On the first run it plays on every screen that shows
    nothing yet, so a new installation has content straight away; added later, it plays nowhere until you choose."""
    examples = []
    if settings.supervisor_token:
        try:
            examples = await _examples_from_home_assistant(settings)
        except Exception as err:  # noqa: BLE001 - fall back to generic examples
            _LOGGER.warning("Could not build examples from Home Assistant: %s", err)
    if len(examples) < 2:
        examples = [(name, template_id, dict(values), None) for name, template_id, values in _GENERIC_EXAMPLES]
    created = []
    for name, template_id, values, refresh in examples:
        try:
            created.append(_store_example(settings, name[:80], template_id, values, refresh))
        except Exception as err:  # noqa: BLE001 - one bad example must not stop the rest
            _LOGGER.warning("Could not create example %s: %s", name, err)
    (settings.data_dir / "examples_added").write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    items = [item for item in created if item.get("type") != "notification"]  # notifications belong in rules
    if items:
        try:
            free = [device["id"] for device in get_devices(settings) if not device.get("assignment")] if first_run else []
            playlist = save_playlist(settings, {"name": "Examples", "design_ids": [item["id"] for item in items],
                                                "interval_seconds": 3600, "target_device_ids": free, "enabled": True})
            if free:
                set_assignments(settings, free, {"type": "playlist", "playlist_id": playlist["id"]})
                for device_id in free:
                    display_item(settings, device_id, items[0], assignment={"type": "playlist", "playlist_id": playlist["id"]})
        except Exception as err:  # noqa: BLE001 - the items are there even if the playlist fails
            _LOGGER.warning("Could not create the examples playlist: %s", err)
    return created


async def _live_values(settings: Settings, template_id: str, values: dict, refresh: dict,
                       current: datetime, *, picked: bool = False) -> dict:
    """Fill an item's values from its live sources. picked=True also sets titles from the source."""
    values = dict(values)
    weather_entity = refresh.get("weather_entity")
    if weather_entity:
        state = await _ha_api_get(settings, f"states/{quote(weather_entity, safe='.')}")
        attrs = state.get("attributes", {})
        values["location"] = attrs.get("friendly_name", weather_entity)
        unit = attrs.get("temperature_unit") or attrs.get("unit_of_measurement") or "°C"
        values["temperature"] = f"{attrs['temperature']} {unit}" if attrs.get("temperature") is not None else state.get("state", "")
        values["condition"] = state.get("state", "Unknown")

    calendar_entity = refresh.get("calendar_entity")
    if calendar_entity:
        days = {"today": 1, "3 days": 3, "week": 7}.get(str(values.get("show", "")), 3)
        start = current.astimezone(timezone.utc)
        end = start + timedelta(days=days)
        events = await _ha_api_get(
            settings,
            f"calendars/{quote(calendar_entity, safe='.')}",
            {"start": start.isoformat(), "end": end.isoformat()},
        )
        values["events"] = _calendar_text(events, limit=6)
        values["calendar_entity_id"] = calendar_entity
        if template_id == "weekly_menu":
            values["days"] = _calendar_text(events, limit=7)
        if picked and template_id == "agenda":
            state = await _ha_api_get(settings, f"states/{quote(calendar_entity, safe='.')}")
            values["calendar"] = (state.get("attributes") or {}).get("friendly_name", calendar_entity)

    if refresh.get("ics"):
        ics_url = load_ics_url(settings.data_dir)
        if not ics_url:
            raise IcsError("No ICS feed is connected")
        payload = await asyncio.to_thread(fetch_ics, ics_url)
        values["events"] = _calendar_text(parse_ics_events(payload, days=3, now=current))

    if refresh.get("sensor_entity"):
        entity_id = refresh["sensor_entity"]
        shown = _sensor_display(await _ha_api_get(settings, f"states/{quote(entity_id, safe='.')}"))
        values.update({"entity_id": entity_id, "value": shown["value"], "unit": shown["unit"],
                       "alert_active": "true" if shown["alert"] else "false"})
        if picked:
            area = (await _sensor_areas(settings)).get(entity_id, "")
            values["friendly_name"] = _short_sensor_name(shown["name"], area, shown["device_class"])
            values["subline"] = area
        elif not values.get("friendly_name"):
            values["friendly_name"] = shown["name"]

    if refresh.get("todo_entity"):
        entity_id = refresh["todo_entity"]
        response = await _ha_api_post(settings, "services/todo/get_items", {"entity_id": entity_id}, return_response=True)
        response = response.get("service_response", response) if isinstance(response, dict) else {}
        list_data = response.get(entity_id, {}) if isinstance(response, dict) else {}
        tasks = [item.get("summary", "") for item in list_data.get("items", [])
                 if isinstance(item, dict) and item.get("status") != "completed"]
        values["todo_entity_id"] = entity_id
        if template_id == "reminders":
            values["items"] = "\n".join(tasks) or "Nothing on this list"
            if picked or not values.get("list"):
                state = await _ha_api_get(settings, f"states/{quote(entity_id, safe='.')}")
                values["list"] = (state.get("attributes") or {}).get("friendly_name", entity_id)
        elif template_id == "weekly_menu":
            values["days"] = "\n".join(tasks[:7])
    return values


def _save_drawing_canvas(folder: Path, data: bytes) -> None:
    """A drawing's sharp working copy (at most 1200×900), so it can be edited again without blur."""
    image = Image.open(io.BytesIO(data)).convert("RGB")
    image.thumbnail((1200, 900), Image.Resampling.LANCZOS)
    image.save(folder / "drawing.png", format="PNG", optimize=True)


def _atomic_bytes(path: Path, data: bytes) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(data)
    temp.replace(path)


async def _refresh_dynamic_designs(settings: Settings, now: datetime | None = None) -> None:
    """Refresh live items from HA or ICS, keeping their last good frame on errors."""
    root = settings.data_dir / "designs"
    if not root.is_dir():
        return
    current = now or datetime.now().astimezone()
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        metadata_path = folder / "design.json"
        metadata = _read_json(metadata_path, None)
        if not isinstance(metadata, dict):
            continue
        refresh = metadata.get("source_refresh")
        if not isinstance(refresh, dict) or not refresh.get("enabled"):
            continue
        attempt = metadata.get("source_refresh_attempt_at")
        try:
            elapsed = (current - datetime.fromisoformat(attempt)).total_seconds() if attempt else float("inf")
        except (ValueError, TypeError):
            elapsed = float("inf")
        if elapsed < int(refresh.get("interval_minutes", 60)) * 60:
            continue

        template_id = metadata.get("template")
        if not template_id or not any(item["id"] == template_id and item.get("live") for item in TEMPLATE_SPECS):
            continue
        values = dict(metadata.get("config") or metadata.get("template_values") or {})
        try:
            values = await _live_values(settings, template_id, values, refresh, current)
            result = render_rgb(create_template(template_id, values).tobytes()) if metadata.get("type") == "photo" else render_flat(create_template(template_id, values).tobytes())
            metadata["template_values"] = values
            metadata["config"] = values
            metadata["updated_at"] = current.astimezone(timezone.utc).isoformat()
            metadata["source_refresh_attempt_at"] = current.isoformat()
            metadata["source_refresh_error"] = None
            _atomic_bytes(folder / "frame.bin", result.frame)
            _atomic_bytes(folder / "preview.png", result.preview_png())
            _atomic_bytes(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2).encode())
            for device in get_devices(settings):
                state = get_device_state(settings, device["id"])
                current_item = state.get("current_item") or state.get("current_design") or {}
                if current_item.get("id") == metadata.get("id"):
                    assignment = device.get("assignment") or {"type": "item", "item_id": metadata["id"]}
                    display_item(settings, device["id"], metadata, assignment=assignment,
                                 slice_info=assignment.get("slice"))
        except Exception as err:  # noqa: BLE001 - preserve current design if one data source fails
            metadata["source_refresh_attempt_at"] = current.isoformat()
            metadata["source_refresh_error"] = str(err)[:200]
            _atomic_bytes(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2).encode())
            _LOGGER.warning("Source refresh failed for design %s: %s", metadata.get("id"), err)


async def _schedule_tick(settings: Settings) -> None:
    """Advance each assigned playlist and apply/restore targeted rule overrides."""
    now = datetime.now().astimezone()
    await _refresh_dynamic_designs(settings, now)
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
            source_rule = next((item for item in list_rules(settings) if item.get("id") == state.get("rule_id")), None)
            trigger = source_rule.get("trigger", {}) if source_rule else {}
            if trigger.get("type") == "state":
                observed = await _ha_entity_state(settings, trigger["entity_id"])
                expired = observed is not None and observed != trigger["to_state"]
        if expired:
            prior = state.get("assignment")
            if prior and prior.get("type") == "item":
                design = _read_json(settings.data_dir / "designs" / prior.get("item_id", "") / "design.json", None)
                if design:
                    display_item(settings, device["id"], design, assignment=prior,
                                 slice_info=prior.get("slice"))
                else:
                    set_assignment(settings, device["id"], None)
            else:
                set_assignment(settings, device["id"], prior)
            runtime["overrides"].pop(device["id"], None)
            changed = True

    # Each playlist advances independently; all assigned screens see that same item.
    inventory = get_devices(settings)
    for playlist in playlists.values():
        if not playlist.get("enabled") or not playlist.get("design_ids"):
            continue
        assigned = [device for device in inventory
                    if (device.get("assignment") or {}).get("type") == "playlist"
                    and (device.get("assignment") or {}).get("playlist_id") == playlist["id"]
                    and not device.get("paused")
                    and device["id"] not in runtime.get("overrides", {})]
        targets = set(playlist.get("target_device_ids") or [device["id"] for device in assigned])
        def screen_is_quiet(device: dict) -> bool:
            quiet = (device.get("applied_settings") or device["settings"])["quiet"]
            return _in_quiet_window(now, quiet["from"] or playlist.get("quiet_start"),
                                    quiet["to"] or playlist.get("quiet_end"))
        assigned = [device for device in assigned if device["id"] in targets and not screen_is_quiet(device)]
        if not assigned:
            continue
        record = playback.get(playlist["id"], {})
        try:
            elapsed = (now - datetime.fromisoformat(record.get("last_at", ""))).total_seconds()
        except (ValueError, TypeError):
            elapsed = float("inf")
        if record.get("last_at") and elapsed < int(playlist.get("interval_seconds", 3600)):
            continue
        index = int(record.get("index", -1) + 1) % len(playlist["design_ids"])
        design = _read_json(settings.data_dir / "designs" / playlist["design_ids"][index] / "design.json", None)
        if design:
            for device in assigned:
                display_item(settings, device["id"], design,
                             assignment={"type": "playlist", "playlist_id": playlist["id"]})
            playback[playlist["id"]] = {"index": index, "last_at": now.isoformat()}
            changed = True

    def apply_override(rule: dict) -> None:
        design = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None)
        if not design:
            return
        expires_at = None if rule.get("duration") == "until_change" else (
            now + timedelta(seconds=int(rule.get("duration", 600)))
        ).isoformat()
        overrides = runtime.setdefault("overrides", {})
        for device_id in rule.get("target_device_ids", ["simulator"]):
            try:
                device = get_device(settings, device_id)
            except HTTPException:
                continue
            previous = overrides.get(device_id, {}).get("assignment", device.get("assignment"))
            display_item(settings, device_id, design,
                         assignment={"type": "item", "item_id": design["id"], "rule_id": rule["id"]})
            overrides[device_id] = {"assignment": previous, "expires_at": expires_at,
                                    "rule_id": rule["id"], "until_change": expires_at is None}
        runtime.setdefault("rules", {})[rule["id"]] = {"fired": now.isoformat()}

    for rule in list_rules(settings):
        if not rule.get("enabled"):
            continue
        trigger = rule["trigger"]
        fire_key = None
        if trigger["type"] == "time":
            fire_key = f"{now.date().isoformat()} {trigger['at']}"
            previous = runtime.get("rules", {}).get(rule["id"], {}).get("fired")
            should_fire = now.strftime("%H:%M") == trigger["at"] and previous != fire_key
        else:
            observed = await _ha_entity_state(settings, trigger["entity_id"])
            previous = runtime.setdefault("rules", {}).get(rule["id"], {}).get("state")
            should_fire = observed == trigger["to_state"] and previous != observed
            runtime["rules"].setdefault(rule["id"], {})["state"] = observed
            changed = True
        targets = rule.get("target_device_ids", ["simulator"])
        if should_fire and not _in_quiet_window(now, rule.get("quiet_start"), rule.get("quiet_end")) and targets:
            apply_override(rule)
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
        display_item(settings, device_id, design,
                     assignment={"type": "item", "item_id": design["id"], "rule_id": rule["id"]})
        duration = rule.get("duration", 600)
        expires = None if duration == "until_change" else (now + timedelta(seconds=int(duration))).isoformat()
        overrides[device_id] = {"assignment": previous, "expires_at": expires,
                                "rule_id": rule["id"], "until_change": expires is None}
    _write_schedule(runtime_path, runtime)


def _sync_playlist_devices(settings: Settings, playlist: dict) -> None:
    """Keep screen assignments and the playlist target list in sync."""
    targets = set(playlist.get("target_device_ids", []))
    for device in get_devices(settings):
        assignment = device.get("assignment") or {}
        if assignment.get("type") == "playlist" and assignment.get("playlist_id") == playlist["id"] and device["id"] not in targets:
            set_assignment(settings, device["id"], None)
        elif device["id"] in targets:
            set_assignment(settings, device["id"], {"type": "playlist", "playlist_id": playlist["id"]})


def _detach_devices_from_playlists(settings: Settings, device_ids: list[str], keep_playlist: str | None = None) -> list[dict]:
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


def _read_json(path: Path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


async def _run_scheduler(settings: Settings) -> None:
    while True:
        try:
            await _schedule_tick(settings)
        except Exception:  # noqa: BLE001 - keep the service alive after one bad rule
            _LOGGER.exception("PicPak playback scheduler could not complete this cycle")
        await asyncio.sleep(15)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="PicPak Builder", version=__version__, docs_url="/api/docs", redoc_url=None)
    app.state.settings = settings
    app.state.integration = None
    app.state.scheduler_task = None

    @app.on_event("startup")
    async def _startup() -> None:
        result = ensure_integration(settings)
        app.state.integration = result
        _LOGGER.info("PicPak Builder %s started (HA app: %s, integration: %s)",
                     __version__, settings.is_ha_app, result.status)
        app.state.scheduler_task = asyncio.create_task(_run_scheduler(settings))

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        task = app.state.scheduler_task
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/info")
    async def info() -> dict:
        integration = app.state.integration
        return {
            "version": __version__,
            "mode": "ha_app" if settings.is_ha_app else "standalone",
            "panel": {"width": WIDTH, "height": HEIGHT, "frame_bytes": FRAME_BYTES},
            "integration": {
                "bundled_version": bundled_version(),
                "status": integration.status if integration else "pending",
                "detail": integration.detail if integration else None,
            },
            "devices": get_devices(settings),
        }

    @app.post("/api/render/preview")
    async def render_preview(file: UploadFile = File(...)) -> Response:
        """Convert an upload to the panel format and return a PNG preview."""
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Image exceeds 20 MB")
        try:
            original = fit_image(Image.open(io.BytesIO(data)))
            result = render_rgb(original.tobytes())
        except Exception as err:  # noqa: BLE001 - onbekende of kapotte image
            raise HTTPException(400, f"Could not read image: {err}") from err
        return Response(content=result.preview_png(), media_type="image/png")

    @app.get("/api/designs")
    async def list_designs() -> list[dict]:
        """List locally stored rendered designs. The very first time, an empty library is filled with examples."""
        root = settings.data_dir / "designs"
        empty = not root.exists() or not any(folder.is_dir() for folder in root.iterdir())
        if empty and not (settings.data_dir / "examples_added").exists():
            await _add_examples(settings, first_run=True)
        if not root.exists():
            return []
        designs = []
        for folder in root.iterdir():
            if folder.is_dir():
                try:
                    designs.append(_read_design(folder))
                except HTTPException:
                    _LOGGER.warning("Skipping unreadable design: %s", folder.name)
        return sorted(designs, key=lambda item: item.get("updated_at", ""), reverse=True)

    @app.get("/api/fonts")
    async def list_fonts() -> dict:
        """Typefaces installed in the app image, and which family 'sans', 'serif' and 'mono' resolve to."""
        return font_catalog()

    @app.post("/api/library/examples", status_code=201)
    async def add_examples() -> list[dict]:
        """Add example items again (from Home Assistant when available)."""
        return await _add_examples(settings)

    @app.get("/api/templates")
    async def list_templates() -> list[dict]:
        """Return the built-in layout catalog and its editable fields."""
        return list(TEMPLATE_SPECS)

    @app.get("/api/home-assistant/entities")
    async def home_assistant_entities(domain: str = "weather") -> list[dict]:
        """List supported Home Assistant entities for live item data."""
        if domain not in {"weather", "sensor", "calendar", "todo", "script"}:
            raise HTTPException(422, "Supported Home Assistant domains: weather, sensor, calendar, todo")
        states = await _ha_api_get(settings, "states")
        return [
            {"entity_id": item["entity_id"], "name": item.get("attributes", {}).get("friendly_name", item["entity_id"]),
             "state": item.get("state"), "attributes": item.get("attributes", {})}
            for item in states
            if isinstance(item, dict) and item.get("entity_id", "").startswith(f"{domain}.")
        ]

    @app.get("/api/home-assistant/sensors")
    async def home_assistant_sensors() -> list[dict]:
        """All sensors and binary sensors with display value, unit and area, most useful first."""
        return await _ranked_sensors(settings)

    @app.post("/api/home-assistant/fill")
    async def home_assistant_fill(payload: dict = Body(...)) -> dict:
        """Fill an item's fields from a chosen Home Assistant source, exactly as live refresh would."""
        template_id = payload.get("template_id")
        values = payload.get("values") or {}
        if not isinstance(template_id, str) or not isinstance(values, dict):
            raise HTTPException(422, "Send template_id and values")
        refresh = _parse_source_refresh(json.dumps({**(payload.get("refresh") or {}), "enabled": True}), template_id)
        return await _live_values(settings, template_id, {str(k): str(v) for k, v in values.items()}, refresh,
                                  datetime.now().astimezone(), picked=bool(payload.get("picked", True)))

    @app.get("/api/home-assistant/calendars/{entity_id}/events")
    async def home_assistant_calendar_events(entity_id: str, days: int = 1) -> list[dict]:
        """Read upcoming calendar events via Home Assistant's REST calendar endpoint."""
        if not re.fullmatch(r"calendar\.[a-z0-9_]+", entity_id):
            raise HTTPException(422, "Invalid calendar entity")
        if not 1 <= days <= 14:
            raise HTTPException(422, "Choose a period of 1 to 14 days")
        start = datetime.now(timezone.utc)
        end = start + timedelta(days=days)
        return await _ha_api_get(
            settings,
            f"calendars/{quote(entity_id, safe='.')}",
            {"start": start.isoformat(), "end": end.isoformat()},
        )

    @app.post("/api/sources/ics/connect")
    async def connect_ics(payload: dict = Body(...)) -> dict:
        """Verify a user-selected ICS URL and save it privately for later refreshes."""
        try:
            url = validate_ics_url(payload.get("url"))
        except IcsError as err:
            raise HTTPException(422, str(err)) from err
        try:
            content = await asyncio.to_thread(fetch_ics, url)
            events = await asyncio.to_thread(parse_ics_events, content, days=3)
        except IcsError as err:
            raise HTTPException(502, str(err)) from err
        await asyncio.to_thread(save_ics_url, settings.data_dir, url)
        return {"connected": True, "upcoming_events": len(events)}

    @app.get("/api/sources/ics/status")
    async def ics_status() -> dict:
        return {"connected": load_ics_url(settings.data_dir) is not None}

    @app.get("/api/sources/ics/events")
    async def ics_events(days: int = 3) -> list[dict]:
        if not 1 <= days <= 14:
            raise HTTPException(422, "Choose a period of 1 to 14 days")
        url = load_ics_url(settings.data_dir)
        if not url:
            raise HTTPException(409, "Connect an ICS feed first")
        try:
            content = await asyncio.to_thread(fetch_ics, url)
            return await asyncio.to_thread(parse_ics_events, content, days=days)
        except IcsError as err:
            raise HTTPException(502, str(err)) from err

    @app.delete("/api/sources/ics", status_code=204)
    async def disconnect_ics() -> Response:
        (settings.data_dir / "ics-source.json").unlink(missing_ok=True)
        return Response(status_code=204)

    @app.get("/api/power-profile")
    async def get_power_profile() -> dict:
        profile = _read_json(settings.data_dir / "power-profile.json", None)
        return {"profile": profile if isinstance(profile, dict) else None}

    @app.put("/api/power-profile")
    async def save_power_profile(payload: dict = Body(...)) -> dict:
        try:
            profile = validate_battery_profile(payload)
        except BatteryProfileError as err:
            raise HTTPException(422, str(err)) from err
        _write_schedule(settings.data_dir / "power-profile.json", profile)
        return {"profile": profile}

    @app.get("/api/power-estimate")
    async def power_estimate(interval_minutes: int = 60) -> dict:
        profile = _read_json(settings.data_dir / "power-profile.json", None)
        if not isinstance(profile, dict):
            raise HTTPException(409, "Enter measured battery values first")
        try:
            result = estimate_battery(profile, interval_minutes)
        except BatteryProfileError as err:
            raise HTTPException(422, str(err)) from err
        return {"estimate": result, "basis": "User-provided measurements; not measured by PicPak Builder"}

    @app.post("/api/sources/immich/connect")
    async def connect_immich(payload: dict = Body(...)) -> dict:
        """Validate an Immich API key and store it in the private app data folder."""
        base_url, api_key = payload.get("url"), payload.get("api_key")
        try:
            from .immich import validate_connection
            url, key = validate_connection(base_url, api_key)
            result = await asyncio.to_thread(
                immich_request, url, key, "search/metadata", payload={"page": 1, "size": 1}
            )
            if not isinstance(result, dict):
                raise ImmichError("Immich returned no metadata results")
            await asyncio.to_thread(save_immich_config, settings.data_dir, url, key)
        except (ImmichError, ValueError) as err:
            raise HTTPException(422, str(err)) from err
        return {"connected": True, "url": url, "sample_count": len(parse_assets(result))}

    @app.get("/api/sources/immich/status")
    async def immich_status() -> dict:
        config = load_immich_config(settings.data_dir)
        return {"connected": bool(config), "url": config["url"] if config else None}

    @app.get("/api/sources/immich/assets")
    async def immich_assets(limit: int = 24) -> list[dict]:
        if not 1 <= limit <= 50:
            raise HTTPException(422, "Choose between 1 and 50 photos")
        config = load_immich_config(settings.data_dir)
        if not config:
            raise HTTPException(409, "Connect to Immich first")
        try:
            result = await asyncio.to_thread(
                immich_request, config["url"], config["api_key"], "search/metadata",
                payload={"page": 1, "size": limit},
            )
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        return [asset for asset in parse_assets(result) if asset["type"] == "IMAGE"]

    @app.get("/api/sources/immich/assets/{asset_id}/thumbnail")
    async def immich_thumbnail(asset_id: str) -> Response:
        if not IMMICH_ASSET_ID.fullmatch(asset_id):
            raise HTTPException(422, "Invalid Immich asset ID")
        config = load_immich_config(settings.data_dir)
        if not config:
            raise HTTPException(409, "Connect to Immich first")
        try:
            body, media_type = await asyncio.to_thread(
                immich_request, config["url"], config["api_key"],
                f"assets/{asset_id}/thumbnail?{urlencode({'size': 'preview'})}",
            )
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        if not isinstance(body, bytes) or not media_type.startswith("image/"):
            raise HTTPException(502, "Immich did not return an image preview")
        return Response(body, media_type=media_type, headers={"Cache-Control": "private, max-age=300"})

    @app.post("/api/designs/immich/{asset_id}", status_code=201)
    async def import_immich_asset(asset_id: str) -> dict:
        if not IMMICH_ASSET_ID.fullmatch(asset_id):
            raise HTTPException(422, "Invalid Immich asset ID")
        config = load_immich_config(settings.data_dir)
        if not config:
            raise HTTPException(409, "Connect to Immich first")
        try:
            data, media_type = await asyncio.to_thread(
                immich_request, config["url"], config["api_key"],
                f"assets/{asset_id}/thumbnail?{urlencode({'size': 'preview'})}",
            )
            if not isinstance(data, bytes) or not media_type.startswith("image/"):
                raise ImmichError("Immich did not return an image preview")
            original = fit_image(Image.open(io.BytesIO(data)))
            result = render_rgb(original.tobytes())
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        except Exception as err:  # noqa: BLE001 - reject unsupported image data
            raise HTTPException(422, "Could not process the Immich image") from err
        return _store_design(settings, f"Immich {asset_id[:8]}", result,
                             source_filename=f"{asset_id}.jpg", template_id="photo",
                             template_values={"immich_asset_id": asset_id}, source_image=original,
                             original_image=original, design_type="photo")

    @app.get("/api/playlists")
    async def get_playlists() -> list[dict]:
        return list_playlists(settings)

    @app.post("/api/playlists", status_code=201)
    async def create_playlist(payload: dict = Body(...)) -> dict:
        saved = save_playlist(settings, payload)
        _sync_playlist_devices(settings, saved)
        return saved

    @app.put("/api/playlists/{playlist_id}")
    async def update_playlist(playlist_id: str, payload: dict = Body(...)) -> dict:
        saved = save_playlist(settings, payload, playlist_id)
        _sync_playlist_devices(settings, saved)
        return saved

    @app.delete("/api/playlists/{playlist_id}", status_code=204)
    async def remove_playlist(playlist_id: str) -> Response:
        delete_playlist(settings, playlist_id)
        return Response(status_code=204)

    @app.get("/api/rules")
    async def get_rules() -> list[dict]:
        return list_rules(settings)

    @app.post("/api/rules", status_code=201)
    async def create_rule(payload: dict = Body(...)) -> dict:
        return save_rule(settings, payload)

    @app.put("/api/rules/{rule_id}")
    async def update_rule(rule_id: str, payload: dict = Body(...)) -> dict:
        return save_rule(settings, payload, rule_id)

    @app.delete("/api/rules/{rule_id}", status_code=204)
    async def remove_rule(rule_id: str) -> Response:
        delete_rule(settings, rule_id)
        return Response(status_code=204)

    @app.post("/api/rules/{rule_id}/test")
    async def test_rule(rule_id: str) -> dict:
        rule = next((item for item in list_rules(settings) if item.get("id") == rule_id), None)
        if rule is None:
            raise HTTPException(404, "Rule not found")
        await _test_rule(settings, rule)
        return {"tested": True, "devices": get_devices(settings)}

    @app.post("/api/notify", status_code=201)
    async def notify(payload: dict = Body(...)) -> dict:
        """Render a notification card and show it on the current output target."""
        title = payload.get("title", "PicPak")
        message = payload.get("message")
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise HTTPException(422, "Enter a title of up to 80 characters")
        if not isinstance(message, str) or not message.strip() or len(message) > 500:
            raise HTTPException(422, "Enter a message of up to 500 characters")
        result = render_flat(create_template("notification", {
            "title": title.strip(), "subtitle": message.strip()
        }).tobytes())
        design = _store_design(settings, f"Notification: {title.strip()[:60]}", result,
                               template_id="notification",
                               template_values={"title": title.strip(), "subtitle": message.strip()},
                               source_image=create_template("notification", {
                                   "title": title.strip(), "subtitle": message.strip()
                               }), design_type="notification")
        target_ids = payload.get("target_device_ids")
        devices = get_devices(settings)
        if target_ids is None:
            target_ids = [device["id"] for device in devices]
        if not isinstance(target_ids, list) or not target_ids or any(not isinstance(value, str) for value in target_ids):
            raise HTTPException(422, "Choose one or more target screens")
        shown = []
        for device_id in dict.fromkeys(target_ids):
            shown.append(display_item(settings, device_id, design,
                                      assignment={"type": "item", "item_id": design["id"], "slice": None}))
        return {"design": design, "devices": shown}

    @app.post("/api/templates/{template_id}/preview")
    async def template_preview(
        template_id: str,
        values: str = Form("{}"),
        file: UploadFile | None = File(None),
    ) -> Response:
        """Render a template preview in measured panel colors."""
        source = None
        if file:
            data = await file.read(MAX_UPLOAD + 1)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, "Image exceeds 20 MB")
            try:
                source = fit_image(Image.open(io.BytesIO(data)))
            except Exception as err:  # noqa: BLE001 - bad upload
                raise HTTPException(400, f"Could not read image: {err}") from err
        try:
            template = create_template(template_id, _parse_values(values), source)
            spec = next((item for item in TEMPLATE_SPECS if item["id"] == template_id), None)
            result = (render_rgb if spec and spec.get("type") == "photo" else render_flat)(template.tobytes())
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        return Response(content=result.preview_png(), media_type="image/png")

    @app.post("/api/designs/template", status_code=201)
    async def save_template_design(
        name: str = Form(...),
        template_id: str = Form(...),
        values: str = Form("{}"),
        source_refresh: str = Form("{}"),
        file: UploadFile | None = File(None),
        layer: UploadFile | None = File(None),
    ) -> dict:
        """Render and persist a named built-in template design.

        For a drawing, `file` is the finished picture and `layer` the pen strokes without the movable shapes."""
        clean_name = " ".join(name.split()).strip()
        if not clean_name or len(clean_name) > 80:
            raise HTTPException(422, "Enter a name of up to 80 characters")
        source = None
        if file:
            data = await file.read(MAX_UPLOAD + 1)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, "Image exceeds 20 MB")
            try:
                source = fit_image(Image.open(io.BytesIO(data)))
            except Exception as err:  # noqa: BLE001 - bad upload
                raise HTTPException(400, f"Could not read image: {err}") from err
        template_values = _parse_values(values)
        dynamic_sources = _parse_source_refresh(source_refresh, template_id)
        if dynamic_sources:
            if (dynamic_sources.get("weather_entity") or dynamic_sources.get("calendar_entity")) and not settings.supervisor_token:
                raise HTTPException(422, "Home Assistant entities for refresh are available only in HA app mode")
            if dynamic_sources.get("ics") and not load_ics_url(settings.data_dir):
                raise HTTPException(422, "Connect an ICS feed before enabling automatic refresh")
        try:
            image = create_template(template_id, template_values, source)
            spec = next((item for item in TEMPLATE_SPECS if item["id"] == template_id), None)
            design_type = spec.get("type", "photo") if spec else "photo"
            result = (render_rgb if design_type == "photo" else render_flat)(image.tobytes())
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        stored = _store_design(
            settings,
            clean_name,
            result,
            source_filename=file.filename if file else None,
            template_id=template_id,
            template_values=template_values,
            source_refresh=dynamic_sources,
            source_image=image,
            original_image=source if design_type == "photo" else None,
            design_type=design_type,
        )
        if template_id == "drawing" and file:
            layer_data = await layer.read(MAX_UPLOAD + 1) if layer else b""
            _save_drawing_canvas(_design_path(settings, stored["id"]),
                                 layer_data if layer_data and len(layer_data) <= MAX_UPLOAD else data)
        return stored

    @app.post("/api/designs", status_code=201)
    async def save_design(name: str = Form(...), file: UploadFile = File(...)) -> dict:
        """Render and save both the panel preview and the exact BWRY frame bytes."""
        clean_name = " ".join(name.split()).strip()
        if not clean_name or len(clean_name) > 80:
            raise HTTPException(422, "Enter a name of up to 80 characters")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Image exceeds 20 MB")
        try:
            original = fit_image(Image.open(io.BytesIO(data)))
            result = render_rgb(original.tobytes())
        except Exception as err:  # noqa: BLE001 - onbekende of kapotte image
            raise HTTPException(400, f"Could not read image: {err}") from err

        return _store_design(settings, clean_name, result, source_filename=file.filename or "upload",
                             template_id="photo", template_values={}, source_image=original,
                             original_image=original, design_type="photo")

    @app.post("/api/designs/import-folder", status_code=201)
    async def import_folder(files: list[UploadFile] = File(...)) -> dict:
        """Import up to 50 browser-selected local photos as saved designs."""
        if not files or len(files) > 50:
            raise HTTPException(422, "Select between 1 and 50 images")
        total = 0
        imported: list[dict] = []
        rejected: list[dict] = []
        for file in files:
            data = await file.read(MAX_UPLOAD + 1)
            total += len(data)
            if len(data) > MAX_UPLOAD or total > 100 * 1024 * 1024:
                raise HTTPException(413, "Folder import is limited to 100 MB total and 20 MB per image")
            if not data:
                rejected.append({"name": Path(file.filename or "image").name, "reason": "empty file"})
                continue
            try:
                original = fit_image(Image.open(io.BytesIO(data)))
                result = render_rgb(original.tobytes())
            except Exception as err:  # noqa: BLE001 - skip unsupported or damaged files
                rejected.append({"name": Path(file.filename or "image").name, "reason": str(err)[:160]})
                continue
            name = Path(file.filename or "Image").stem[:70] or "Image"
            imported.append(_store_design(settings, name, result, source_filename=file.filename or "upload",
                                          template_id="photo", template_values={}, source_image=original,
                                          original_image=original, design_type="photo"))
        return {"imported": imported, "rejected": rejected}

    @app.get("/api/designs/{design_id}")
    async def get_design(design_id: str) -> dict:
        return _read_design(_design_path(settings, design_id))

    @app.get("/api/designs/{design_id}/frame")
    async def download_frame(design_id: str) -> Response:
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        return FileResponse(path / "frame.bin", media_type="application/octet-stream",
                            filename=f"{metadata['name']}.bin")

    @app.get("/api/designs/{design_id}/preview")
    async def get_preview(design_id: str) -> Response:
        path = _design_path(settings, design_id)
        _read_design(path)
        return FileResponse(path / "preview.png", media_type="image/png")

    @app.get("/api/designs/{design_id}/source")
    async def get_source(design_id: str) -> Response:
        """The item's full-colour source image (a drawing's own pixels), used to keep editing a drawing."""
        path = _design_path(settings, design_id)
        source = path / "drawing.png" if (path / "drawing.png").is_file() else path / "source.png"
        if not source.is_file():
            raise HTTPException(404, "This item has no source image")
        return FileResponse(source, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/designs/{design_id}/original")
    async def get_original(design_id: str) -> Response:
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        original = path / "original.png"
        if metadata.get("type") != "photo" or not original.is_file():
            raise HTTPException(404, "This item has no original photo")
        return FileResponse(original, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/designs/{design_id}/preview-slice")
    async def preview_slice(design_id: str, index: int, count: int) -> Response:
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        if count < 2 or count > 4 or index < 0 or index >= count:
            raise HTTPException(422, "Choose a valid slice of 2 to 4 screens")
        source_path = path / "source.png"
        source = Image.open(source_path if source_path.is_file() else path / "preview.png").convert("RGB")
        left, right = source.width * index // count, source.width * (index + 1) // count
        sliced = source.crop((left, 0, right, source.height)).resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        renderer = render_rgb if metadata.get("type") == "photo" else render_flat
        return Response(renderer(sliced.tobytes()).preview_png(), media_type="image/png")

    @app.put("/api/designs/{design_id}")
    async def update_design(design_id: str, payload: dict = Body(...)) -> dict:
        path = _design_path(settings, design_id)
        metadata = _read_design(path)
        name = payload.get("name", metadata.get("name"))
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise HTTPException(422, "Enter a name of up to 80 characters")
        config = payload.get("config", metadata.get("config", metadata.get("template_values", {})))
        if not isinstance(config, dict):
            raise HTTPException(422, "Item configuration must be an object")
        template_id = metadata.get("template")
        raw_refresh = payload.get("source_refresh", metadata.get("source_refresh") or {"enabled": False})
        try:
            source_refresh = _parse_source_refresh(json.dumps(raw_refresh), template_id) if template_id else None
        except (TypeError, ValueError) as err:
            raise HTTPException(422, "Refresh settings must be valid JSON") from err
        if source_refresh and (source_refresh.get("weather_entity") or source_refresh.get("calendar_entity") or source_refresh.get("sensor_entity") or source_refresh.get("todo_entity")) and not settings.supervisor_token:
            raise HTTPException(422, "Home Assistant entities for refresh are available only in HA app mode")
        if source_refresh and source_refresh.get("ics") and not load_ics_url(settings.data_dir):
            raise HTTPException(422, "Connect an ICS feed before enabling automatic refresh")
        source_path = path / "source.png"
        source = Image.open(source_path).convert("RGB") if source_path.is_file() else None
        item_type = metadata.get("type", "photo")
        image_data = payload.get("image")
        if image_data is not None:
            if template_id != "drawing" or not isinstance(image_data, str) or "," not in image_data:
                raise HTTPException(422, "Only drawings accept a new image")
            try:
                raw = base64.b64decode(image_data.split(",", 1)[1], validate=True)
                if len(raw) > MAX_UPLOAD:
                    raise HTTPException(413, "Image exceeds 20 MB")
                source = fit_image(Image.open(io.BytesIO(raw)))
                layer_data = payload.get("layer")
                layer_raw = base64.b64decode(layer_data.split(",", 1)[1], validate=True) \
                    if isinstance(layer_data, str) and "," in layer_data else raw
                if len(layer_raw) > MAX_UPLOAD:
                    raise HTTPException(413, "Image exceeds 20 MB")
                _save_drawing_canvas(path, layer_raw)
            except HTTPException:
                raise
            except Exception as err:  # noqa: BLE001 - bad image data
                raise HTTPException(400, f"Could not read the drawing: {err}") from err
        if item_type == "photo":
            original_path = path / "original.png"
            if not original_path.is_file():
                raise HTTPException(409, "This photo predates original-image storage and cannot be re-edited")
            adjustment = payload.get("adjust", metadata.get("adjust", {}))
            if not isinstance(adjustment, dict):
                raise HTTPException(422, "Photo adjustments must be an object")
            try:
                brightness = float(adjustment.get("brightness", 0))
                contrast = float(adjustment.get("contrast", 0))
            except (TypeError, ValueError) as err:
                raise HTTPException(422, "Brightness and contrast must be numbers") from err
            if not -80 <= brightness <= 80 or not -60 <= contrast <= 90:
                raise HTTPException(422, "Brightness or contrast is outside the supported range")
            original = Image.open(original_path).convert("RGB")
            adjusted = ImageEnhance.Brightness(original).enhance(max(0.1, 1 + brightness / 100))
            adjusted = ImageEnhance.Contrast(adjusted).enhance(max(0.1, 1 + contrast / 100))
            source = adjusted
            result = render_rgb(adjusted.tobytes())
            metadata["adjust"] = {"brightness": brightness, "contrast": contrast}
            metadata["source_filename"] = metadata.get("source_filename")
            adjusted.save(source_path, format="PNG", optimize=True)
        else:
            try:
                rendered = create_template(template_id, config, source)
                result = render_rgb(rendered.tobytes()) if item_type == "photo" else render_flat(rendered.tobytes())
            except ValueError as err:
                raise HTTPException(422, str(err)) from err
            rendered.save(source_path, format="PNG", optimize=True)
            metadata["template_values"] = config
            metadata["config"] = config
        metadata["name"] = name.strip()
        metadata["source_refresh"] = source_refresh
        metadata["updated_at"] = datetime.now(timezone.utc).isoformat()
        (path / "frame.bin").write_bytes(result.frame)
        (path / "preview.png").write_bytes(result.preview_png())
        (path / "design.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        for device in get_devices(settings):
            state = get_device_state(settings, device["id"])
            current = state.get("current_item") or state.get("current_design") or {}
            assignment = device.get("assignment") or {}
            if current.get("id") == design_id and assignment.get("type") != "playlist":
                display_item(settings, device["id"], metadata, assignment=assignment)
        return metadata

    @app.delete("/api/designs/{design_id}", status_code=204)
    async def delete_design(design_id: str) -> Response:
        path = _design_path(settings, design_id)
        _read_design(path)
        if any(item.get("design_id") == design_id for item in list_rules(settings)):
            raise HTTPException(409, "Remove the rule that uses this design first")
        # Deleting an item also takes it out of playlists; a playlist left empty is removed with it.
        playlists = list_playlists(settings)
        if any(design_id in item.get("design_ids", []) for item in playlists):
            emptied = []
            for item in playlists:
                if design_id in item.get("design_ids", []):
                    item["design_ids"] = [value for value in item["design_ids"] if value != design_id]
                    if item["design_ids"]:
                        item["position"] = int(item.get("position", 0)) % len(item["design_ids"])
                    else:
                        emptied.append(item["id"])
            _write_schedule(settings.data_dir / "playlists.json", playlists)
            for playlist_id in emptied:
                delete_playlist(settings, playlist_id)
        shutil.rmtree(path)
        return Response(status_code=204)

    @app.get("/api/devices")
    async def list_devices() -> list[dict]:
        """Return the ordered screen inventory and last known display state."""
        return get_devices(settings)

    async def c6_service(service, payload):
        result = await _ha_api_post(settings, "services/picpak/" + service, payload,
                                    return_response=True, timeout=110 if "frame" in payload else 25)
        response = result.get("service_response") if isinstance(result, dict) else None
        if not isinstance(response, dict):
            raise HTTPException(502, "Update the PicPak integration and restart Home Assistant")
        return response

    @app.get("/api/devices/discovered")
    async def discovered_screens():
        if not settings.is_ha_app:
            return []
        rows = (await c6_service("nearby", {})).get("screens", [])
        linked = {d.get("ble_address") for d in get_devices(settings)}
        return [{**r, "already_added": r["address"] in linked} for r in rows]

    @app.post("/api/devices/discovered/{address}/identify")
    async def identify_nearby(address: str):
        return await c6_service("contact_c6", {"address": address})

    @app.post("/api/devices/{device_id}/send-frame")
    async def send_c6_frame(device_id: str):
        device = get_device(settings, device_id)
        if not device.get("ble_address"):
            raise HTTPException(422, "Choose a linked C6")
        path = device_image_path(settings, device_id, "frame.bin")
        if not path.is_file():
            raise HTTPException(409, "Choose content for this screen first")
        return await c6_service("contact_c6", {"address": device["ble_address"],
                                "frame": base64.b64encode(path.read_bytes()).decode("ascii")})

    @app.post("/api/devices", status_code=201)
    async def add_device(payload: dict = Body(...)) -> dict:
        """Add a development simulator representing another PicPak screen."""
        kind = payload.get("kind", "simulator")
        if kind not in ("simulator", "c6"):
            raise HTTPException(422, "Choose a simulated screen")
        assignment = payload.get("assignment")
        design = None
        if assignment is not None:
            if not isinstance(assignment, dict):
                raise HTTPException(422, "Choose first content")
            if assignment.get("type") == "playlist":
                playlist = next((p for p in list_playlists(settings) if p["id"] == assignment.get("playlist_id")), None)
                if not playlist or not playlist.get("design_ids"):
                    raise HTTPException(422, "Choose a playlist with content")
                first_id = playlist["design_ids"][0]
            elif assignment.get("type") == "item" and isinstance(assignment.get("item_id"), str):
                first_id = assignment["item_id"]
            else:
                raise HTTPException(422, "Choose an item or playlist")
            design = _read_design(_design_path(settings, first_id))
        address = None
        if kind == "c6":
            address = payload.get("discovery_token")
            if not isinstance(address, str) or not any(r["address"] == address for r in await discovered_screens()):
                raise HTTPException(422, "Choose a nearby C6")
            identity = await identify_nearby(address)
            if identity.get("hw_version") != "C6-SIM":
                raise HTTPException(422, "Unexpected board identity")
            if any(d.get("ble_address") == address for d in get_devices(settings)):
                raise HTTPException(409, "Screen already added")
        screen = create_simulated_device(settings, payload.get("name"), payload.get("case_color", "black"))
        if address:
            update_device(settings, screen["id"], {"ble_address": address, "firmware": {"mode": "c6",
                          "version": identity.get("sw_version")}, "serial": identity.get("serial")})
        if assignment:
            try:
                await assign_screens({"device_ids": [screen["id"]], "assignment": assignment})
                if assignment["type"] == "playlist":
                    display_item(settings, screen["id"], design)
            except Exception:
                _detach_devices_from_playlists(settings, [screen["id"]])
                remove_device(settings, screen["id"])
                raise
        return get_device(settings, screen["id"])

    @app.post("/api/devices/assign")
    async def assign_screens(payload: dict = Body(...)) -> dict:
        device_ids = payload.get("device_ids")
        assignment = payload.get("assignment")
        if not isinstance(device_ids, list) or not device_ids or any(not isinstance(value, str) for value in device_ids):
            raise HTTPException(422, "Choose one or more screens")
        if len(set(device_ids)) != len(device_ids):
            raise HTTPException(422, "Choose each screen only once")
        for device_id in device_ids:
            get_device(settings, device_id)
        if assignment is not None:
            if not isinstance(assignment, dict) or assignment.get("type") not in {"item", "playlist"}:
                raise HTTPException(422, "Choose an item or playlist assignment")
            if assignment["type"] == "item":
                item_id = assignment.get("item_id")
                if not isinstance(item_id, str):
                    raise HTTPException(422, "An item assignment needs an item ID")
                design = _read_design(_design_path(settings, item_id))
                split = assignment.get("slice")
                if split is not None and (not isinstance(split, dict) or isinstance(split.get("count"), bool)
                                          or split.get("count") not in {2, 3, 4}
                                          or len(device_ids) != split.get("count")
                                          or len(set(device_ids)) != len(device_ids)):
                    raise HTTPException(422, "Choose 2–4 unique screens, one for each image slice")
                _detach_devices_from_playlists(settings, device_ids)
                set_assignments(settings, device_ids, assignment)
                devices = [get_device(settings, device_id) for device_id in device_ids]
                for position, device in enumerate(devices):
                    slice_info = {"index": position, "count": len(devices)} if split else None
                    display_item(settings, device["id"], design,
                                 assignment={"type": "item", "item_id": item_id, "slice": slice_info},
                                 slice_info=slice_info)
                return {"devices": get_devices(settings)}
            playlist_id = assignment.get("playlist_id")
            playlists = list_playlists(settings)
            playlist = next((item for item in playlists if item.get("id") == playlist_id), None)
            if playlist is None:
                raise HTTPException(404, "Playlist not found")
            playlists = _detach_devices_from_playlists(settings, device_ids, keep_playlist=playlist_id)
            playlist = next(item for item in playlists if item.get("id") == playlist_id)
            set_assignments(settings, device_ids, assignment)
            playlist["target_device_ids"] = sorted(set(playlist.get("target_device_ids", [])) | set(device_ids))
            _write_schedule(settings.data_dir / "playlists.json", playlists)
        else:
            _detach_devices_from_playlists(settings, device_ids)
            set_assignments(settings, device_ids, None)
        return {"devices": get_devices(settings)}

    @app.patch("/api/devices/{device_id}")
    async def rename_device(device_id: str, payload: dict = Body(...)) -> dict:
        if not payload or set(payload) - {"name", "area_id"}:
            raise HTTPException(422, "Choose a screen name or area")
        if "name" in payload:
            name = payload["name"]
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
                raise HTTPException(422, "Enter a screen name of up to 60 characters")
            payload["name"] = name.strip()
        area = payload.get("area_id")
        if area is not None and (not isinstance(area, str) or len(area) > 100):
            raise HTTPException(422, "Invalid area")
        return update_device(settings, device_id, payload)

    @app.put("/api/devices/order")
    async def order_screens(payload: list = Body(...)) -> list:
        reorder_devices(settings, payload)
        return get_devices(settings)

    async def validate_mapping(mapping: dict) -> None:
        if not isinstance(mapping, dict) or set(mapping) != {"single", "double", "long"}:
            raise HTTPException(422, "Choose actions for single, double and long press")
        for choice in mapping.values():
            if not isinstance(choice, dict):
                raise HTTPException(422, "Invalid button action")
            action = choice.get("action")
            allowed = ("next_item", "previous_item", "show_item", "switch_playlist", "toggle_pause",
                       "show_status", "refresh_now", "none", "send_to_ha", "run_script")
            if action not in allowed or (action in ("send_to_ha", "run_script") and not settings.is_ha_app):
                raise HTTPException(422, "Choose an available button action")
            parameter = {"show_item": "item_id", "switch_playlist": "playlist_id", "run_script": "entity_id"}.get(action)
            if set(choice) != ({"action", parameter} if parameter else {"action"}):
                raise HTTPException(422, "Choose a target for this action")
            if parameter and not isinstance(choice[parameter], str):
                raise HTTPException(422, "Invalid action target")
            if action == "show_item":
                _read_design(_design_path(settings, choice[parameter]))
            elif action == "switch_playlist" and not any(p["id"] == choice[parameter] for p in list_playlists(settings)):
                raise HTTPException(422, "Playlist not found")
            elif action == "run_script":
                if not re.fullmatch(r"script\.[a-z0-9_]+", choice[parameter]):
                    raise HTTPException(422, "Choose a Home Assistant script")
                await _ha_api_get(settings, "states/" + choice[parameter])

    @app.get("/api/settings/new-screens")
    async def new_screen_defaults() -> dict:
        return default_preferences(settings)

    @app.put("/api/settings/new-screens")
    async def save_new_screen_defaults(payload: dict = Body(...)) -> dict:
        if (set(payload) != {"button", "checkin_minutes", "connection"}
                or type(payload["checkin_minutes"]) is not int
                or payload["checkin_minutes"] not in (5, 15, 30, 60, 180)
                or payload["connection"] not in ("ble", "ble_wifi")):
            raise HTTPException(422, "Invalid defaults for new screens")
        await validate_mapping(payload["button"])
        _write_schedule(settings.data_dir / "new-screens.json", payload)
        return payload

    @app.put("/api/devices/{device_id}/settings")
    async def save_screen_settings(device_id: str, payload: dict = Body(...)) -> dict:
        await validate_mapping(payload.get("button"))
        return update_settings(settings, device_id, payload)

    @app.post("/api/devices/{device_id}/refresh")
    async def refresh_screen(device_id: str) -> dict:
        return checkin(settings, device_id)

    @app.post("/api/devices/{device_id}/press")
    async def press_button(device_id: str, payload: dict = Body(...)) -> dict:
        press = payload.get("press")
        if set(payload) != {"press"} or press not in ("single", "double", "long"):
            raise HTTPException(422, "Choose single, double or long press")
        device = checkin(settings, device_id)
        choice = device["settings"]["button"][press]
        action = choice["action"]
        now = datetime.now(timezone.utc)
        event = {"screen_id": device_id, "press": press, "action": action, "pressed_at": now.isoformat()}
        playlist_id = (device.get("assignment") or {}).get("playlist_id")
        if action == "switch_playlist":
            playlist_id = choice["playlist_id"]
            await assign_screens({"device_ids": [device_id], "assignment": {"type": "playlist", "playlist_id": playlist_id}})
        if action in ("next_item", "previous_item", "switch_playlist"):
            playlist = next((p for p in list_playlists(settings) if p["id"] == playlist_id), {})
            items = playlist.get("design_ids", [])
            if items:
                shown = (get_device_state(settings, device_id).get("current_item") or {}).get("id")
                index = 0
                if shown in items and action != "switch_playlist":
                    index = (items.index(shown) + (-1 if action == "previous_item" else 1)) % len(items)
                display_item(settings, device_id, _read_design(_design_path(settings, items[index])))
        elif action == "show_item":
            await assign_screens({"device_ids": [device_id], "assignment": {"type": "item", "item_id": choice["item_id"]}})
        elif action == "toggle_pause":
            update_device(settings, device_id, {"paused": not device.get("paused", False)})
        elif action == "show_status":
            update_device(settings, device_id, {"status_until": (now + timedelta(seconds=30)).isoformat()})
        update_device(settings, device_id, {"last_press": event})
        if settings.is_ha_app:
            await _ha_api_post(settings, "events/picpak_builder_press", event)
            if action == "run_script":
                await _ha_api_post(settings, "services/script/turn_on", {"entity_id": choice["entity_id"]})
        return event

    @app.delete("/api/devices/{device_id}", status_code=204)
    async def remove_screen(device_id: str, clear: bool = False) -> Response:
        get_device(settings, device_id)
        _detach_devices_from_playlists(settings, [device_id])
        rules = list_rules(settings)
        for rule in rules:
            targets = rule.get("target_device_ids", ["simulator"])
            if device_id in targets:
                rule["target_device_ids"] = [key for key in targets if key != device_id]
                if not rule["target_device_ids"]:
                    rule["enabled"] = False
        _write_schedule(settings.data_dir / "rules.json", rules)
        remove_device(settings, device_id)
        if clear:
            shutil.rmtree(settings.data_dir / "devices" / device_id, ignore_errors=True)
            if device_id == "simulator":
                shutil.rmtree(settings.data_dir / "simulator", ignore_errors=True)
        return Response(status_code=204)

    @app.get("/api/devices/{device_id}/preview")
    async def device_preview(device_id: str) -> Response:
        path = device_image_path(settings, device_id, "preview.png")
        if not path.is_file():
            raise HTTPException(404, "This screen has no displayed item yet")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/devices/{device_id}/frame")
    async def device_frame(device_id: str) -> Response:
        path = device_image_path(settings, device_id, "frame.bin")
        if not path.is_file():
            raise HTTPException(404, "This screen has no displayed item yet")
        return FileResponse(path, media_type="application/octet-stream", filename=f"{device_id}-frame.bin")

    @app.post("/api/devices/{device_id}/show")
    async def show_on_device(device_id: str, payload: dict = Body(...)) -> dict:
        item_id = payload.get("item_id", payload.get("design_id"))
        if not isinstance(item_id, str):
            raise HTTPException(422, "item_id is required")
        design = _read_design(_design_path(settings, item_id))
        return display_item(settings, device_id, design,
                            assignment={"type": "item", "item_id": item_id, "slice": None})

    @app.post("/api/devices/simulator/show")
    async def simulator_show(payload: dict = Body(...)) -> dict:
        """Show a previously rendered design on the simulator."""
        design_id = payload.get("design_id")
        if not isinstance(design_id, str):
            raise HTTPException(422, "design_id is required")
        design = _read_design(_design_path(settings, design_id))
        return _save_simulator_state(settings, design)

    @app.get("/api/devices/simulator/preview")
    async def simulator_preview() -> Response:
        """Return the image currently displayed by the simulator."""
        path = settings.data_dir / "simulator" / "preview.png"
        if not path.is_file():
            raise HTTPException(404, "The simulator is not displaying a design yet")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/devices/simulator/frame")
    async def simulator_frame() -> Response:
        """Return the exact 30,000-byte framebuffer currently held by the simulator."""
        path = settings.data_dir / "simulator" / "frame.bin"
        if not path.is_file():
            raise HTTPException(404, "The simulator is not displaying a design yet")
        return FileResponse(path, media_type="application/octet-stream", filename="picpak-frame.bin")

    @app.get("/")
    async def index() -> Response:
        # Versioned asset URLs, so an update is never hidden behind a cached app.js or app.css.
        html = (UI_DIR / "index.html").read_text(encoding="utf-8")
        for asset in ("ui/app.css", "ui/app.js"):
            html = html.replace(f'"{asset}"', f'"{asset}?v={__version__}"')
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @app.middleware("http")
    async def _revalidate_ui(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/ui/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
    return app
