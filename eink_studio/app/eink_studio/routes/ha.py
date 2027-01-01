from __future__ import annotations
import json

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import Body, HTTPException

from eink_studio.config import Settings

from fastapi import APIRouter
from eink_studio.designs_store import _parse_source_refresh
from eink_studio import ha_client
from eink_studio.ics import IcsError
from eink_studio.rain import RainError
from eink_studio.vault import VaultError


# For items: weather up to script. For rules: the others.
DOMAINS = (
    "weather",
    "sensor",
    "calendar",
    "todo",
    "script",
    "light",
    "person",
    "switch",
    "input_boolean",
)


def build_router(settings: Settings):
    router = APIRouter()

    @router.get("/api/home-assistant/areas")
    async def areas():
        template = """[{% for id in areas() %}{{ {'id': id, 'name': area_name(id)} | to_json }}{% if not loop.last %},{% endif %}{% endfor %}]"""
        try:
            rows = json.loads(await ha_client._ha_template(settings, template))
        except (ValueError, OSError) as exc:
            raise HTTPException(502, "Could not read Home Assistant areas") from exc
        return sorted(rows, key=lambda row: row["name"].casefold())

    @router.get("/api/home-assistant/entities")
    async def home_assistant_entities(domain: str = "weather") -> list[dict]:
        """List supported Home Assistant entities for live item data."""
        if domain not in DOMAINS:
            raise HTTPException(422, f"Supported Home Assistant domains: {', '.join(DOMAINS)}")
        states = await ha_client._ha_api_get(settings, "states")
        return [
            {
                "entity_id": item["entity_id"],
                "name": item.get("attributes", {}).get("friendly_name", item["entity_id"]),
                "state": item.get("state"),
                "attributes": item.get("attributes", {}),
            }
            for item in states
            if isinstance(item, dict) and item.get("entity_id", "").startswith(f"{domain}.")
        ]

    @router.get("/api/home-assistant/sensors")
    async def home_assistant_sensors() -> list[dict]:
        """All sensors and binary sensors with display value, unit and area, most useful first."""
        return await ha_client._ranked_sensors(settings)

    @router.get("/api/home-assistant/rooms")
    async def home_assistant_rooms() -> dict:
        """What can tell the temperature of a room or outside, the most likely first, with a comfort zone for each."""
        return await ha_client.room_choices(settings)

    @router.post("/api/home-assistant/fill")
    async def home_assistant_fill(payload: dict = Body(...)) -> dict:
        """Fill an item's fields from a chosen Home Assistant source, exactly as live refresh would."""
        template_id = payload.get("template_id")
        values = payload.get("values") or {}
        if not isinstance(template_id, str) or not isinstance(values, dict):
            raise HTTPException(422, "Send template_id and values")
        refresh = _parse_source_refresh(
            json.dumps({**(payload.get("refresh") or {}), "enabled": True}), template_id
        )
        try:
            return await ha_client._live_values(
                settings,
                template_id,
                {str(k): str(v) for k, v in values.items()},
                refresh,
                datetime.now().astimezone(),
                picked=bool(payload.get("picked", True)),
            )
        except (IcsError, RainError, VaultError) as err:
            raise HTTPException(502, str(err)) from err

    @router.get("/api/home-assistant/calendars/{entity_id}/events")
    async def home_assistant_calendar_events(entity_id: str, days: int = 1) -> list[dict]:
        """Read upcoming calendar events via Home Assistant's REST calendar endpoint."""
        if not re.fullmatch(r"calendar\.[a-z0-9_]+", entity_id):
            raise HTTPException(422, "Invalid calendar entity")
        if not 1 <= days <= 14:
            raise HTTPException(422, "Choose a period of 1 to 14 days")
        start = datetime.now(timezone.utc)
        end = start + timedelta(days=days)
        return await ha_client._ha_api_get(
            settings,
            f"calendars/{quote(entity_id, safe='.')}",
            {"start": start.isoformat(), "end": end.isoformat()},
        )

    return router
