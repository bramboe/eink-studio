from __future__ import annotations

import io
import json
import logging
from datetime import datetime, timezone


from .config import Settings
from .render import render_flat, render_rgb
from .render.templates import TEMPLATE_SPECS, create_template
from .devices import (
    display_item,
    get_device_state,
    list_devices as get_devices,
)

from eink_studio import ha_client
from eink_studio.storage import _atomic_bytes, _read_json

_LOGGER = logging.getLogger(__name__)


async def _refresh_dynamic_designs(settings: Settings, now: datetime | None = None) -> None:
    """Refresh live items from HA or ICS, keeping their last good frame on errors."""
    root = settings.data_dir / "designs"
    if not root.is_dir():
        return
    current = now or datetime.now().astimezone()
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        metadata_path = folder / "design.json"
        metadata = _read_json(metadata_path, None)
        if not isinstance(metadata, dict):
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

        template_id = metadata.get("template")
        if not template_id or not any(
            item["id"] == template_id and item.get("live") for item in TEMPLATE_SPECS
        ):
            continue
        values = dict(metadata.get("config") or metadata.get("template_values") or {})
        try:
            values = await ha_client._live_values(settings, template_id, values, refresh, current)
            image = create_template(template_id, values)
            result = (
                render_rgb(image.tobytes())
                if metadata.get("type") == "photo"
                else render_flat(image.tobytes())
            )
            metadata["template_values"] = values
            metadata["config"] = values
            metadata["updated_at"] = current.astimezone(timezone.utc).isoformat()
            metadata["source_refresh_attempt_at"] = current.isoformat()
            metadata["source_refresh_error"] = None
            _atomic_bytes(folder / "frame.bin", result.frame)
            _atomic_bytes(folder / "preview.png", result.preview_png())
            if metadata.get("type") != "photo":
                clean = io.BytesIO()
                image.save(clean, format="PNG", optimize=True)
                _atomic_bytes(folder / "source.png", clean.getvalue())
            _atomic_bytes(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2).encode())
            for device in get_devices(settings):
                state = get_device_state(settings, device["id"])
                current_item = state.get("current_item") or state.get("current_design") or {}
                if current_item.get("id") == metadata.get("id"):
                    assignment = device.get("assignment") or {"type": "item", "item_id": metadata["id"]}
                    display_item(
                        settings,
                        device["id"],
                        metadata,
                        assignment=assignment,
                        slice_info=assignment.get("slice"),
                    )
        except Exception as err:  # noqa: BLE001 - preserve current design if one data source fails
            metadata["source_refresh_attempt_at"] = current.isoformat()
            metadata["source_refresh_error"] = str(err)[:200]
            _atomic_bytes(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2).encode())
            _LOGGER.warning("Source refresh failed for design %s: %s", metadata.get("id"), err)
