from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, HTTPException

from eink_studio import albums
from eink_studio.config import Settings
from eink_studio.designs_store import _design_path, _read_design
from eink_studio.icloud import AlbumError
from eink_studio.refresh import _write_metadata


def build_router(settings: Settings):
    router = APIRouter()

    def album_item(design_id: str):
        folder = _design_path(settings, design_id)
        metadata = _read_design(folder)
        if not metadata.get("album"):
            raise HTTPException(404, "This item has no album")
        return folder, metadata

    @router.post("/api/albums", status_code=201)
    async def add_album(payload: dict = Body(...)) -> dict:
        """A new photo item that shows the photos of an iCloud shared album in turn."""
        name = payload.get("name")
        if name is not None and (not isinstance(name, str) or len(name.strip()) > 80):
            raise HTTPException(422, "Enter a name of up to 80 characters")
        try:
            return await albums.create(
                settings,
                payload.get("link"),
                name,
                payload.get("order", "shuffle"),
                payload.get("interval_minutes", 1440),
            )
        except (AlbumError, ValueError) as err:
            raise HTTPException(422, str(err)) from err

    @router.put("/api/albums/{design_id}")
    def change_album(design_id: str, payload: dict = Body(...)) -> dict:
        """How the photos follow each other, and how often."""
        folder, metadata = album_item(design_id)
        try:
            chosen = albums.clean_settings(payload.get("order"), payload.get("interval_minutes"))
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        metadata["album"].update(chosen)
        _write_metadata(folder, metadata)
        return metadata

    @router.post("/api/albums/{design_id}/next")
    async def show_next(design_id: str) -> dict:
        folder, _ = album_item(design_id)
        try:
            return await albums.next_photo(settings, folder, datetime.now().astimezone())
        except AlbumError as err:
            raise HTTPException(502, str(err)) from err

    return router
