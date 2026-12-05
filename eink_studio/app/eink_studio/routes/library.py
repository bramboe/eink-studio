from __future__ import annotations

import logging

from fastapi import HTTPException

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

    @router.post("/api/library/examples", status_code=201)
    async def add_examples() -> list[dict]:
        """Add example items again (from Home Assistant when available)."""
        return await _add_examples(settings)

    return router
