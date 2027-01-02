"""Groups of screens: make one in the app or with the buttons of the frames, change it, end it."""

from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Response

from eink_studio import groups, together
from eink_studio.config import Settings
from eink_studio.devices import get_device, list_devices, update_device


def build_router(settings: Settings, pairing: groups.Pairing, assign) -> APIRouter:
    """`assign` puts content on screens, as POST /api/devices/assign does."""
    router = APIRouter()

    def save(payload: dict, group_id: str | None = None) -> dict:
        if set(payload) - {"name", "device_ids", "gap_mm"}:
            raise HTTPException(422, "A group has a name, screens and the space between them")
        known = {device["id"]: device["name"] for device in list_devices(settings)}
        try:
            group = groups.save_group(settings, payload, known, group_id)
        except groups.GroupError as err:
            raise HTTPException(422, str(err)) from err
        except KeyError as err:
            raise HTTPException(404, "This group is no longer here") from err
        for id_ in group["device_ids"]:
            if get_device(settings, id_).get("added_with"):  # the offer to group it is answered
                update_device(settings, id_, {"added_with": None})
        return group

    @router.get("/api/groups")
    def list_groups() -> list[dict]:
        return groups.list_groups(settings)

    @router.post("/api/groups", status_code=201)
    def make_group(payload: dict = Body(...)) -> dict:
        return save(payload)

    @router.post("/api/groups/pairing")
    def listen(payload: dict = Body(...)) -> dict:
        """The buttons pressed since number `after`. While the app keeps asking, a press does nothing else."""
        after = payload.get("after")
        if after is not None and type(after) is not int:
            raise HTTPException(422, "Give the number of the last answer")
        return pairing.listen(after)

    @router.delete("/api/groups/pairing", status_code=204)
    def stop_listening() -> Response:
        pairing.stop()
        return Response(status_code=204)

    @router.patch("/api/groups/{group_id}")
    async def change_group(group_id: str, payload: dict = Body(...)) -> dict:
        before = next((group for group in groups.list_groups(settings) if group["id"] == group_id), None)
        group = save(payload, group_id)
        shown = together.shown_together(settings, before)
        new = [id_ for id_ in group["device_ids"] if id_ not in before["device_ids"]]
        if shown and new:  # they join in: in one picture, or where the others are in their playlist
            ids = new if shown["type"] == "playlist" else group["device_ids"]
            await assign({"device_ids": ids, "assignment": {**shown, "slice": {"count": len(ids)}}})
        together.settle(settings)
        return group

    @router.delete("/api/groups/{group_id}", status_code=204)
    def end_group(group_id: str) -> Response:
        try:
            groups.remove_group(settings, group_id)
        except KeyError as err:
            raise HTTPException(404, "This group is no longer here") from err
        together.settle(settings)
        return Response(status_code=204)

    return router
