"""*Show status* on a real frame: a page with its battery, signal and what it shows, for about two minutes.

The frame asks for its image, shows the page and comes back soon for the content. It tells its battery and signal after
it has asked, so those are from the check-in before this one; the page says when that was.
"""

from __future__ import annotations

from datetime import datetime

from .config import Settings
from .devices import get_device_state
from .panels import panel_for, render_for
from .render.status import status_image
from .schedule import list_playlists, list_rules
from .storage import _read_json

STAYS_FOR = 120  # seconds, until the frame comes back for its content


def signal_word(rssi: int) -> str:
    """The words the app uses for it too (ui/screen-page.js)."""
    return "Excellent" if rssi >= -60 else "Good" if rssi >= -70 else "Fair" if rssi >= -80 else "Weak"


def every(minutes: int) -> str:
    if minutes % 60:
        return f"Every {minutes} minutes"
    return "Every hour" if minutes == 60 else f"Every {minutes // 60} hours"


def when(value: str | None, now: datetime) -> str | None:
    try:
        moment = datetime.fromisoformat(value or "").astimezone(now.tzinfo)
    except ValueError:
        return None
    if moment.date() == now.date():
        return f"{moment:%H:%M}"
    return f"{moment.day} {moment:%B}, {moment:%H:%M}"


def rows(settings: Settings, device: dict, now: datetime) -> list[tuple[str, str]]:
    item = (get_device_state(settings, device["id"]).get("current_item") or {}).get("name")
    assignment = device.get("assignment") or {}
    override = (_read_json(settings.data_dir / "rule-runtime.json", {}).get("overrides") or {}).get(
        device["id"]
    )
    found = [("Showing", item or "Nothing yet")]
    playlist = next((p for p in list_playlists(settings) if p["id"] == assignment.get("playlist_id")), None)
    if playlist:
        paused = " (paused)" if device.get("paused") else ""
        found.append(("Playlist", f"{playlist['name']}{paused}"))
    elif device.get("paused"):
        found.append(("Playlist", "Paused"))
    if override and override.get("rule_id"):
        rule = next((r for r in list_rules(settings) if r["id"] == override["rule_id"]), None)
        if rule:
            found.append(("Rule", rule["name"]))
    if device.get("battery_percent") is not None:
        charging = ", charging" if device.get("charging") else ""
        found.append(("Battery", f"{device['battery_percent']}%{charging}"))
    if device.get("rssi") is not None:
        over = "Bluetooth" if device.get("last_link") == "bluetooth" else "Wi-Fi"
        found.append((over, signal_word(device["rssi"])))
    seen = when(device.get("last_seen"), now)
    if seen:
        found.append(("Last check-in", seen))
    found.append(("Checks in", every(device["settings"]["checkin_minutes"])))
    version = (device.get("firmware") or {}).get("version")
    if version:
        found.append(("Firmware", version))
    return found


def frame(settings: Settings, device: dict, now: datetime) -> bytes:
    """The page as the panel gets it, before it is turned for a frame that hangs upside down."""
    portrait = device["settings"].get("orientation") == "portrait"
    minutes = round(STAYS_FOR / 60)
    image = status_image(
        device["name"],
        rows(settings, device, now),
        f"Your image comes back in about {minutes} minutes.",
        portrait=portrait,
    )
    return render_for(panel_for(device), image, photo=False, portrait=portrait).frame
