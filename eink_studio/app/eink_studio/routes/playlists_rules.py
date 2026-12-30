from __future__ import annotations


from fastapi import Body, HTTPException
from fastapi.responses import Response

from eink_studio import insights
from eink_studio.config import Settings
from eink_studio.render import render_flat
from eink_studio.render.templates import create_template
from eink_studio.schedule import (
    delete_playlist,
    delete_rule,
    list_playlists,
    list_rules,
    save_playlist,
    save_rule,
)
from eink_studio.devices import (
    display_item,
    list_devices as get_devices,
)

from fastapi import APIRouter
from eink_studio.designs_store import _store_design
from eink_studio.scheduler import _test_rule, _sync_playlist_devices
from eink_studio.examples import _add_example_rule, _ensure_example_rule


def build_router(settings: Settings):
    router = APIRouter()

    @router.get("/api/playlists")
    async def get_playlists() -> list[dict]:
        return list_playlists(settings)

    @router.post("/api/playlists", status_code=201)
    async def create_playlist(payload: dict = Body(...)) -> dict:
        saved = save_playlist(settings, payload)
        _sync_playlist_devices(settings, saved)
        return saved

    @router.put("/api/playlists/{playlist_id}")
    async def update_playlist(playlist_id: str, payload: dict = Body(...)) -> dict:
        saved = save_playlist(settings, payload, playlist_id)
        insights.edited(settings, "playlists", playlist_id)
        _sync_playlist_devices(settings, saved)
        return saved

    @router.delete("/api/playlists/{playlist_id}", status_code=204)
    async def remove_playlist(playlist_id: str) -> Response:
        delete_playlist(settings, playlist_id)
        return Response(status_code=204)

    @router.get("/api/rules")
    async def get_rules() -> list[dict]:
        """List rules. Once, when there are none, an example rule (switched off) is added."""
        if (settings.data_dir / "examples_added").exists():
            await _ensure_example_rule(settings)
        return list_rules(settings)

    @router.post("/api/rules/example", status_code=201)
    async def add_example_rule() -> dict:
        """Add the example rule again."""
        rule = await _add_example_rule(settings)
        if rule is None:
            raise HTTPException(422, "Add an item to your library first")
        return rule

    @router.post("/api/rules", status_code=201)
    async def create_rule(payload: dict = Body(...)) -> dict:
        return save_rule(settings, payload)

    @router.put("/api/rules/{rule_id}")
    async def update_rule(rule_id: str, payload: dict = Body(...)) -> dict:
        saved = save_rule(settings, payload, rule_id)
        insights.edited(settings, "rules", rule_id)
        return saved

    @router.delete("/api/rules/{rule_id}", status_code=204)
    async def remove_rule(rule_id: str) -> Response:
        delete_rule(settings, rule_id)
        return Response(status_code=204)

    @router.post("/api/rules/{rule_id}/test")
    async def test_rule(rule_id: str) -> dict:
        rule = next((item for item in list_rules(settings) if item.get("id") == rule_id), None)
        if rule is None:
            raise HTTPException(404, "Rule not found")
        await _test_rule(settings, rule)
        return {"tested": True, "devices": get_devices(settings)}

    @router.post("/api/notify", status_code=201)
    async def notify(payload: dict = Body(...)) -> dict:
        """Render a notification card and show it on the current output target."""
        title = payload.get("title", "PicPak")
        message = payload.get("message")
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise HTTPException(422, "Enter a title of up to 80 characters")
        if not isinstance(message, str) or not message.strip() or len(message) > 500:
            raise HTTPException(422, "Enter a message of up to 500 characters")
        result = render_flat(
            create_template("notification", {"title": title.strip(), "subtitle": message.strip()}).tobytes()
        )
        design = _store_design(
            settings,
            f"Notification: {title.strip()[:60]}",
            result,
            template_id="notification",
            template_values={"title": title.strip(), "subtitle": message.strip()},
            source_image=create_template(
                "notification", {"title": title.strip(), "subtitle": message.strip()}
            ),
            design_type="notification",
        )
        target_ids = payload.get("target_device_ids")
        devices = get_devices(settings)
        if target_ids is None:
            target_ids = [device["id"] for device in devices]
        if (
            not isinstance(target_ids, list)
            or not target_ids
            or any(not isinstance(value, str) for value in target_ids)
        ):
            raise HTTPException(422, "Choose one or more target screens")
        shown = []
        for device_id in dict.fromkeys(target_ids):
            shown.append(
                display_item(
                    settings,
                    device_id,
                    design,
                    assignment={"type": "item", "item_id": design["id"], "slice": None},
                )
            )
        return {"design": design, "devices": shown}

    return router
