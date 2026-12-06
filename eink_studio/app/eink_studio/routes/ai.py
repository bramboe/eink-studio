from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import Response

from eink_studio import ai, ha_client
from eink_studio.config import Settings
from eink_studio.devices import list_devices


def build_router(settings: Settings):
    router = APIRouter()

    async def ha_ai_entities() -> list[dict]:
        """AI Task entities in Home Assistant (Settings > AI); empty outside HA or when there are none."""
        if not settings.is_ha_app:
            return []
        try:
            states = await ha_client._ha_api_get(settings, "states")
        except HTTPException:
            return []
        return [
            {
                "entity_id": s["entity_id"],
                "name": (s.get("attributes") or {}).get("friendly_name") or s["entity_id"],
            }
            for s in states
            if isinstance(s, dict)
            and str(s.get("entity_id", "")).startswith("ai_task.")
            and s.get("state") != "unavailable"
        ]

    @router.get("/api/ai/status")
    async def ai_status() -> dict:
        """Where sentences go, without ever returning the key."""
        entities = await ha_ai_entities()
        own = ai.load_config(settings.data_dir)
        source = "home_assistant" if entities else "own_key" if own else None
        return {
            "available": source is not None,
            "source": source,
            "ha_mode": settings.is_ha_app,
            "ha_entities": entities,
            "own_key": {"provider": own["provider"], "model": own["model"]} if own else None,
            "providers": [{"id": k, "name": v["name"], "model": v["model"]} for k, v in ai.PROVIDERS.items()],
        }

    @router.put("/api/ai/settings")
    async def save_ai_settings(payload: dict = Body(...)) -> dict:
        try:
            saved = ai.save_config(
                settings.data_dir, payload.get("provider"), payload.get("api_key"), payload.get("model")
            )
        except ai.AiError as err:
            raise HTTPException(422, str(err)) from err
        return saved

    @router.delete("/api/ai/settings", status_code=204)
    async def forget_ai_settings() -> Response:
        ai.forget_config(settings.data_dir)
        return Response(status_code=204)

    @router.post("/api/ai/interpret")
    async def interpret(payload: dict = Body(...)) -> dict:
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt or len(prompt) > 500:
            raise HTTPException(422, "Write what your screens should show, in one sentence")
        screens = {d["id"]: d["name"] for d in list_devices(settings)}
        text = ai.instructions(
            prompt,
            list(screens.values()),
            payload.get("kind"),
            settings.is_ha_app,
            datetime.now().astimezone(),
        )
        entities = await ha_ai_entities()
        try:
            if entities:
                call = {"task_name": "E-Ink Studio item", "instructions": text}
                if len(entities) == 1:
                    call["entity_id"] = entities[0]["entity_id"]
                try:
                    result = await ha_client._ha_api_post(
                        settings, "services/ai_task/generate_data", call, return_response=True, timeout=90
                    )
                except HTTPException as err:
                    raise ai.AiError(
                        "Home Assistant's AI could not answer. Check Settings › AI in Home Assistant"
                    ) from err
                raw = ((result or {}).get("service_response") or {}).get("data")
            else:
                config = ai.load_config(settings.data_dir)
                if not config:
                    raise HTTPException(409, "Connect an AI first, in Settings › AI")
                raw = await asyncio.to_thread(ai.ask_provider, config, text)
            return ai.parse_answer(raw, screens, settings.is_ha_app)
        except ai.AiError as err:
            raise HTTPException(502, str(err)) from err

    return router
