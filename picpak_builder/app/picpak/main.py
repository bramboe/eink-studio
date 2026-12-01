"""FastAPI core for PicPak Builder.

Runs behind HA ingress (sidebar panel) or standalone on port 8099.
All UI links are relative so the ingress path works automatically.
"""

from __future__ import annotations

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
from PIL import Image

from . import __version__
from .config import Settings, load_settings
from .battery import BatteryProfileError, estimate as estimate_battery, validate_profile as validate_battery_profile
from .ha_installer import bundled_version, ensure_integration
from .ics import IcsError, fetch as fetch_ics, load_url as load_ics_url, parse_events as parse_ics_events, save_url as save_ics_url, validate_url as validate_ics_url
from .immich import ImmichError, load_config as load_immich_config, parse_assets, request as immich_request, save_config as save_immich_config
from .render import FRAME_BYTES, HEIGHT, WIDTH, fit_image, render_image, render_rgb
from .render.templates import TEMPLATE_SPECS, create_template
from .schedule import (
    _write as _write_schedule,
    delete_playlist,
    delete_rule,
    list_playlists,
    list_rules,
    save_playlist,
    save_rule,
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
    path = settings.data_dir / "simulator" / "state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return {"id": "simulator", "name": "PicPak-simulator", "available": True, **state}
    except (OSError, ValueError):
        return {"id": "simulator", "name": "PicPak-simulator", "available": True,
                "state": "idle", "current_design": None, "updated_at": None}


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
        or len(str(item)) > 1000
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
    if template_id != "weather_calendar":
        raise HTTPException(422, "Automatic refresh is only available for weather + calendar templates")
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
    for key, domain in (("weather_entity", "weather"), ("calendar_entity", "calendar")):
        entity_id = value.get(key)
        if entity_id in (None, ""):
            refresh[key] = None
        elif isinstance(entity_id, str) and re.fullmatch(rf"{domain}\.[a-z0-9_]+", entity_id):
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
) -> dict:
    design_id = uuid.uuid4().hex
    root = settings.data_dir / "designs" / design_id
    root.mkdir(parents=True, exist_ok=False)
    (root / "frame.bin").write_bytes(result.frame)
    (root / "preview.png").write_bytes(result.preview_png())
    metadata = {
        "id": design_id,
        "name": name,
        "source_filename": Path(source_filename).name[:255] if source_filename else None,
        "template": template_id,
        "template_values": template_values,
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
    source = settings.data_dir / "designs" / design["id"]
    if not (source / "frame.bin").is_file() or not (source / "preview.png").is_file():
        raise HTTPException(404, "Rendered design files are missing")
    target = settings.data_dir / "simulator"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "frame.bin", target / "frame.bin")
    shutil.copyfile(source / "preview.png", target / "preview.png")
    state = {
        "state": "displaying",
        "current_design": {"id": design["id"], "name": design["name"]},
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    (target / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": "simulator", "name": "PicPak-simulator", "available": True, **state}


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


def _atomic_bytes(path: Path, data: bytes) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(data)
    temp.replace(path)


async def _refresh_dynamic_designs(settings: Settings, now: datetime | None = None) -> None:
    """Refresh opted-in weather/calendar designs, preserving their last good image on errors."""
    root = settings.data_dir / "designs"
    if not root.is_dir():
        return
    current = now or datetime.now().astimezone()
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        metadata_path = folder / "design.json"
        metadata = _read_json(metadata_path, None)
        if not isinstance(metadata, dict) or metadata.get("template") != "weather_calendar":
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

        values = dict(metadata.get("template_values") or {})
        try:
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
                start = current.astimezone(timezone.utc)
                end = start + timedelta(days=3)
                events = await _ha_api_get(
                    settings,
                    f"calendars/{quote(calendar_entity, safe='.')}",
                    {"start": start.isoformat(), "end": end.isoformat()},
                )
                values["events"] = _calendar_text(events)

            if refresh.get("ics"):
                ics_url = load_ics_url(settings.data_dir)
                if not ics_url:
                    raise IcsError("No ICS feed is connected")
                payload = await asyncio.to_thread(fetch_ics, ics_url)
                values["events"] = _calendar_text(parse_ics_events(payload, days=3, now=current))

            result = render_rgb(create_template("weather_calendar", values).tobytes())
            metadata["template_values"] = values
            metadata["updated_at"] = current.astimezone(timezone.utc).isoformat()
            metadata["source_refresh_attempt_at"] = current.isoformat()
            metadata["source_refresh_error"] = None
            _atomic_bytes(folder / "frame.bin", result.frame)
            _atomic_bytes(folder / "preview.png", result.preview_png())
            _atomic_bytes(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2).encode())
            current_design = _simulator_state(settings).get("current_design") or {}
            if current_design.get("id") == metadata.get("id"):
                _save_simulator_state(settings, metadata)
        except Exception as err:  # noqa: BLE001 - preserve current design if one data source fails
            metadata["source_refresh_attempt_at"] = current.isoformat()
            metadata["source_refresh_error"] = str(err)[:200]
            _atomic_bytes(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2).encode())
            _LOGGER.warning("Source refresh failed for design %s: %s", metadata.get("id"), err)


async def _schedule_tick(settings: Settings) -> None:
    """Advance the virtual frame and fire time/state rules when eligible."""
    now = datetime.now().astimezone()
    await _refresh_dynamic_designs(settings, now)
    playback_file = settings.data_dir / "playback.json"
    playback_state = _read_json(playback_file, {})
    active = next((item for item in list_playlists(settings) if item.get("enabled")), None)
    if active and not _in_quiet_window(now, active.get("quiet_start"), active.get("quiet_end")):
        last_at = playback_state.get("last_at")
        try:
            elapsed = (now - datetime.fromisoformat(last_at)).total_seconds() if last_at else float("inf")
        except ValueError:
            elapsed = float("inf")
        if playback_state.get("playlist_id") != active["id"] or elapsed >= active["interval_seconds"]:
            index = (playback_state.get("index", -1) + 1) % len(active["design_ids"])
            design_path = settings.data_dir / "designs" / active["design_ids"][index]
            design = _read_json(design_path / "design.json", None)
            if design:
                _save_simulator_state(settings, design)
                _write_schedule(playback_file, {
                    "playlist_id": active["id"], "index": index, "last_at": now.isoformat()
                })

    runtime_path = settings.data_dir / "rule-runtime.json"
    runtime = _read_json(runtime_path, {})
    changed = False
    for rule in list_rules(settings):
        if not rule.get("enabled") or _in_quiet_window(now, rule.get("quiet_start"), rule.get("quiet_end")):
            continue
        trigger = rule["trigger"]
        fire_key = None
        if trigger["type"] == "time":
            fire_key = f"{now.date().isoformat()} {trigger['at']}"
            should_fire = now.strftime("%H:%M") == trigger["at"] and runtime.get(rule["id"], {}).get("fired") != fire_key
        else:
            observed = await _ha_entity_state(settings, trigger["entity_id"])
            previous = runtime.get(rule["id"], {}).get("state")
            should_fire = observed == trigger["to_state"] and previous != observed
            runtime[rule["id"]] = {"state": observed}
            changed = True
        if should_fire:
            design = _read_json(settings.data_dir / "designs" / rule["design_id"] / "design.json", None)
            if design:
                _save_simulator_state(settings, design)
            runtime.setdefault(rule["id"], {})["fired"] = fire_key or now.isoformat()
            changed = True
    if changed:
        _write_schedule(runtime_path, runtime)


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
            "devices": [_simulator_state(settings)],
        }

    @app.post("/api/render/preview")
    async def render_preview(file: UploadFile = File(...)) -> Response:
        """Convert an upload to the panel format and return a PNG preview."""
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Image exceeds 20 MB")
        try:
            result = render_image(io.BytesIO(data))
        except Exception as err:  # noqa: BLE001 - onbekende of kapotte image
            raise HTTPException(400, f"Could not read image: {err}") from err
        return Response(content=result.preview_png(), media_type="image/png")

    @app.get("/api/designs")
    async def list_designs() -> list[dict]:
        """List locally stored rendered designs."""
        root = settings.data_dir / "designs"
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

    @app.get("/api/templates")
    async def list_templates() -> list[dict]:
        """Return the built-in layout catalog and its editable fields."""
        return list(TEMPLATE_SPECS)

    @app.get("/api/home-assistant/entities")
    async def home_assistant_entities(domain: str = "weather") -> list[dict]:
        """List weather, sensor, or calendar entities for template data binding."""
        if domain not in {"weather", "sensor", "calendar"}:
            raise HTTPException(422, "Supported Home Assistant domains: weather, sensor, calendar")
        states = await _ha_api_get(settings, "states")
        return [
            {"entity_id": item["entity_id"], "name": item.get("attributes", {}).get("friendly_name", item["entity_id"]),
             "state": item.get("state"), "attributes": item.get("attributes", {})}
            for item in states
            if isinstance(item, dict) and item.get("entity_id", "").startswith(f"{domain}.")
        ]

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
            result = render_image(io.BytesIO(data))
        except ImmichError as err:
            raise HTTPException(502, str(err)) from err
        except Exception as err:  # noqa: BLE001 - reject unsupported image data
            raise HTTPException(422, "Could not process the Immich image") from err
        return _store_design(settings, f"Immich {asset_id[:8]}", result,
                             source_filename=f"{asset_id}.jpg", template_id="photo",
                             template_values={"immich_asset_id": asset_id})

    @app.get("/api/playlists")
    async def get_playlists() -> list[dict]:
        return list_playlists(settings)

    @app.post("/api/playlists", status_code=201)
    async def create_playlist(payload: dict = Body(...)) -> dict:
        return save_playlist(settings, payload)

    @app.put("/api/playlists/{playlist_id}")
    async def update_playlist(playlist_id: str, payload: dict = Body(...)) -> dict:
        return save_playlist(settings, payload, playlist_id)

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

    @app.post("/api/notify", status_code=201)
    async def notify(payload: dict = Body(...)) -> dict:
        """Render a notification card and show it on the current output target."""
        title = payload.get("title", "PicPak")
        message = payload.get("message")
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise HTTPException(422, "Enter a title of up to 80 characters")
        if not isinstance(message, str) or not message.strip() or len(message) > 500:
            raise HTTPException(422, "Enter a message of up to 500 characters")
        result = render_rgb(create_template("notification", {
            "title": title.strip(), "message": message.strip()
        }).tobytes())
        design = _store_design(settings, f"Notification: {title.strip()[:60]}", result,
                               template_id="notification",
                               template_values={"title": title.strip(), "message": message.strip()})
        device = _save_simulator_state(settings, design)
        return {"design": design, "device": device}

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
            result = render_rgb(create_template(template_id, _parse_values(values), source).tobytes())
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
    ) -> dict:
        """Render and persist a named built-in template design."""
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
            result = render_rgb(image.tobytes())
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        return _store_design(
            settings,
            clean_name,
            result,
            source_filename=file.filename if file else None,
            template_id=template_id,
            template_values=template_values,
            source_refresh=dynamic_sources,
        )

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
            result = render_image(io.BytesIO(data))
        except Exception as err:  # noqa: BLE001 - onbekende of kapotte image
            raise HTTPException(400, f"Could not read image: {err}") from err

        return _store_design(settings, clean_name, result, source_filename=file.filename or "upload")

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
                result = render_image(io.BytesIO(data))
            except Exception as err:  # noqa: BLE001 - skip unsupported or damaged files
                rejected.append({"name": Path(file.filename or "image").name, "reason": str(err)[:160]})
                continue
            name = Path(file.filename or "Image").stem[:70] or "Image"
            imported.append(_store_design(settings, name, result, source_filename=file.filename or "upload"))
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

    @app.delete("/api/designs/{design_id}", status_code=204)
    async def delete_design(design_id: str) -> Response:
        path = _design_path(settings, design_id)
        _read_design(path)
        if any(design_id in item.get("design_ids", []) for item in list_playlists(settings)):
            raise HTTPException(409, "Remove the design from the playlist first")
        if any(item.get("design_id") == design_id for item in list_rules(settings)):
            raise HTTPException(409, "Remove the rule that uses this design first")
        shutil.rmtree(path)
        return Response(status_code=204)

    @app.get("/api/devices")
    async def list_devices() -> list[dict]:
        """Show available devices; currently this includes the local simulator."""
        return [_simulator_state(settings)]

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
    async def index() -> FileResponse:
        return FileResponse(UI_DIR / "index.html")

    app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
    return app
