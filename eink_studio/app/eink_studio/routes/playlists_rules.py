from __future__ import annotations

import shutil
from datetime import datetime

from fastapi import Body, HTTPException
from fastapi.responses import Response

from eink_studio import insights, item_bin, rule_messages
from eink_studio.config import Settings
from eink_studio.schedule import (
    list_playlists,
    list_rules,
    save_playlist,
    save_rule,
)
from eink_studio.ai import Reach
from eink_studio.devices import get_device, list_devices as get_devices
from eink_studio.refresh import _render_item
from eink_studio.storage import _read_json

from fastapi import APIRouter
from eink_studio.scheduler import _test_rule, _sync_playlist_devices, subjects_now
from eink_studio.examples import _add_example_rule, _ensure_example_rule

# The item that the action "Show notification" of Home Assistant writes on.
MESSAGE_NAME = "Message from Home Assistant"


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
        item_bin.delete_playlist_alone(settings, playlist_id)
        return Response(status_code=204)

    @router.post("/api/playlists/{playlist_id}/undo-delete")
    async def bring_playlist_back(playlist_id: str) -> dict:
        """Undo, for an hour: with its place in the list and on its screens."""
        return item_bin.undo(settings, "playlists", playlist_id)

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
        return await save_with_message(payload)

    @router.put("/api/rules/{rule_id}")
    async def update_rule(rule_id: str, payload: dict = Body(...)) -> dict:
        saved = await save_with_message(payload, rule_id)
        insights.edited(settings, "rules", rule_id)
        return saved

    async def save_with_message(payload: dict, rule_id: str | None = None) -> dict:
        """Save a rule. `message` holds words of its own: they go in the notification it shows, or in a new one."""
        said = payload.pop("message", None)
        words = rule_messages.words(said) if said is not None else {}
        made = None
        if words and not rule_messages.is_message(settings, payload.get("design_id")):
            name = str(payload.get("name") or "").strip()[:80] or "Message"
            made = rule_messages.make(settings, name, words)
            payload = {**payload, "design_id": made["id"]}
        try:
            saved = save_rule(settings, payload, rule_id)
        except HTTPException:
            if made:
                shutil.rmtree(settings.data_dir / "designs" / made["id"])
            raise
        if words:
            rule_messages.write(settings, saved["design_id"], words, datetime.now().astimezone())
        if rule_messages.has_places(settings, saved["design_id"]) and not on_a_screen(saved["design_id"]):
            # Until it goes off it shows what it would say, in place of {name}.
            now = datetime.now().astimezone()
            subjects, entities = await subjects_now(settings, saved)
            filled = rule_messages.about({id_: entities[id_] for id_ in subjects}, now)
            rule_messages.write(settings, saved["design_id"], filled, now)
        return saved

    def on_a_screen(design_id: str) -> bool:
        return any((d.get("current_item") or {}).get("id") == design_id for d in get_devices(settings))

    @router.delete("/api/rules/{rule_id}", status_code=204)
    async def remove_rule(rule_id: str) -> Response:
        item_bin.delete_rule_alone(settings, rule_id)
        return Response(status_code=204)

    @router.post("/api/rules/{rule_id}/undo-delete")
    async def bring_rule_back(rule_id: str) -> dict:
        return item_bin.undo(settings, "rules", rule_id)

    @router.post("/api/rules/{rule_id}/test")
    async def test_rule(rule_id: str) -> dict:
        rule = next((item for item in list_rules(settings) if item.get("id") == rule_id), None)
        if rule is None:
            raise HTTPException(404, "Rule not found")
        await _test_rule(settings, rule)
        return {"tested": True, "devices": get_devices(settings)}

    @router.post("/api/notify", status_code=201)
    async def notify(payload: dict = Body(...)) -> dict:
        """Show a message for a while; then the screens go back to what they had."""
        title = payload.get("title", "PicPak")
        message = payload.get("message")
        minutes = payload.get("minutes", 60)
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise HTTPException(422, "Enter a title of up to 80 characters")
        if not isinstance(message, str) or not message.strip() or len(message) > 500:
            raise HTTPException(422, "Enter a message of up to 500 characters")
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            raise HTTPException(422, "Choose 1 to 1440 minutes")
        target_ids = payload.get("target_device_ids")
        if target_ids is None:
            target_ids = [device["id"] for device in get_devices(settings)]
        if (
            not isinstance(target_ids, list)
            or not target_ids
            or any(not isinstance(value, str) for value in target_ids)
        ):
            raise HTTPException(422, "Choose one or more target screens")
        target_ids = list(dict.fromkeys(target_ids))
        for device_id in target_ids:
            get_device(settings, device_id)
        design = message_item({"title": title.strip(), "subtitle": message.strip()})
        await _test_rule(
            settings,
            {
                "id": "manual",
                "design_id": design["id"],
                "duration": minutes * 60,
                "target_device_ids": target_ids,
            },
        )
        return {"design": design, "devices": [get_device(settings, device_id) for device_id in target_ids]}

    def message_item(values: dict) -> dict:
        """An earlier message that nothing shows or uses is written over, so the library does not fill up."""
        reach = Reach(settings)
        used = {id_ for playlist in reach.playlists for id_ in playlist.get("design_ids", [])}
        used |= {rule.get("design_id") for rule in reach.rules}
        for path in (settings.data_dir / "designs").glob("*/design.json"):
            item = _read_json(path, None) or {}
            if (
                (item.get("name"), item.get("template")) == (MESSAGE_NAME, "notification")
                and item["id"] not in used
                and not reach.of_item(item["id"])
            ):
                values = {**(item.get("config") or {}), **values}
                _render_item(settings, path.parent, item, values, datetime.now().astimezone(), None)
                return item
        return rule_messages.make(settings, MESSAGE_NAME, values)

    return router
