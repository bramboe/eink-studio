from __future__ import annotations

from fastapi import APIRouter, HTTPException

from eink_studio.config import Settings
from eink_studio.designs_store import _design_path, _read_design
from eink_studio.insights_report import PERIODS, item_line, report


def build_router(settings: Settings):
    router = APIRouter()

    @router.get("/api/insights")
    def get_insights(days: int = 30) -> dict:
        """How much everything was used in the last 7, 30 or 90 days, today included, with tips."""
        if days not in PERIODS:
            raise HTTPException(422, "Choose 7, 30 or 90 days")
        return report(settings, days)

    @router.get("/api/insights/items/{design_id}")
    def get_item_insights(design_id: str) -> dict:
        """The use of one item over everything that is kept, at most a year."""
        _read_design(_design_path(settings, design_id))
        return item_line(settings, design_id)

    return router
