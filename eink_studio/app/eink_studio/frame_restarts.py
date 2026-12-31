"""Restarts a frame did not ask for. It starts again by itself, so without this nobody would know."""

from __future__ import annotations

from datetime import datetime, timezone

from . import activity
from .config import Settings

KEEP = 10
WHY = {"panic", "watchdog", "stuck", "power"}  # crash_core.h in the firmware
DOING = {"start", "wifi", "app", "bluetooth", "store", "draw", "update", "setup", "wait"}


def take(settings: Settings, device: dict, report: dict) -> list[dict]:
    """What to remember of this screen after its report."""
    kept, crash = device.get("restarts") or [], report.get("crash")
    if not isinstance(crash, dict):
        return kept
    times = crash.get("times")
    version = report.get("fw_version")
    row = {
        "why": crash.get("why") if crash.get("why") in WHY else "unknown",
        "doing": crash.get("doing") if crash.get("doing") in DOING else "unknown",
        "times": times if type(times) is int and 1 <= times <= 999 else 1,
        "version": version[:20] if isinstance(version, str) else "",
    }
    activity.record(settings, device["id"], "restarted", **row)
    return [*kept, {"at": datetime.now(timezone.utc).isoformat(), **row}][-KEEP:]
