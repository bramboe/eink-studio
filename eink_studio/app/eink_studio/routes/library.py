from __future__ import annotations

import io
import logging

import segno
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

from eink_studio import item_bin
from eink_studio.config import Settings

from fastapi import APIRouter
from eink_studio.designs_store import _read_design
from eink_studio.examples import _add_examples

_LOGGER = logging.getLogger(__name__)


def build_router(settings: Settings):
    router = APIRouter()

    @router.get("/api/designs")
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
                    design = _read_design(folder)
                    original = "original.png" if design.get("type") == "photo" else "source.png"
                    design["has_original"] = (folder / original).is_file()
                    designs.append(design)
                except HTTPException:
                    _LOGGER.warning("Skipping unreadable design: %s", folder.name)
        return sorted(designs, key=lambda item: item.get("updated_at", ""), reverse=True)

    @router.get("/api/bin")
    def list_bin() -> list[dict]:
        """Deleted items that can still come back."""
        return item_bin.bin_items(settings)

    @router.get("/api/bin/{item_id}/picture")
    def bin_picture(item_id: str) -> FileResponse:
        return FileResponse(item_bin.picture(settings, item_id), media_type="image/png")

    @router.post("/api/bin/{item_id}/restore")
    def restore_from_bin(item_id: str) -> dict:
        """Bring an item back, with its rules, its combinations and its places in playlists."""
        return item_bin.restore_item(settings, item_id)

    @router.delete("/api/bin/{item_id}", status_code=204)
    def delete_for_good(item_id: str) -> Response:
        item_bin.delete_for_good(settings, item_id)
        return Response(status_code=204)

    @router.delete("/api/bin", status_code=204)
    def empty_bin() -> Response:
        item_bin.empty_bin(settings)
        return Response(status_code=204)

    @router.get("/api/qr")
    async def qr_code(text: str) -> Response:
        """An SVG QR code for this app's own address, so a phone can open it."""
        if len(text) > 400 or not text.startswith(("http://", "https://")):
            raise HTTPException(422, "Only a web address can become a QR code")
        out = io.BytesIO()
        segno.make(text, error="m").save(
            out, kind="svg", scale=4, border=0, dark="#17171a", xmldecl=False, omitsize=True
        )
        return Response(out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "max-age=3600"})

    @router.post("/api/library/examples", status_code=201)
    async def add_examples() -> list[dict]:
        """Add example items again (from Home Assistant when available)."""
        return await _add_examples(settings)

    return router
