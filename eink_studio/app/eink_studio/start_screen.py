"""Screens without content show how to fill them: a QR code to that screen in the app."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from urllib.parse import quote, urlsplit

from .config import Settings
from .panels import PANELS, PanelRender, panel_for, render_for
from .render.start import start_image
from .storage import _read_json, write_json


def clean_address(value) -> str:
    """The address the app is opened at, without query or fragment. ValueError for one a phone cannot use."""
    if not isinstance(value, str) or len(value) > 200 or re.search(r"[\s\x00-\x1f]", value):
        raise ValueError("Enter the address you open the app at")
    parts = urlsplit(value)
    _ = parts.port
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("Enter an http(s) address")
    if parts.hostname in ("localhost", "::1", "0.0.0.0") or parts.hostname.startswith("127."):
        raise ValueError("A phone cannot open an address that only works on this computer")
    if "hassio_ingress" in parts.path:
        # Holds a key of the Home Assistant session.
        raise ValueError("This address only works in the current Home Assistant session")
    return f"{parts.scheme}://{parts.netloc}{parts.path or '/'}"


def _file(settings: Settings):
    return settings.data_dir / "app-address.json"


def app_address(settings: Settings) -> str | None:
    try:
        return clean_address((_read_json(_file(settings), None) or {}).get("url"))
    except (ValueError, AttributeError):
        return None


def save_app_address(settings: Settings, value) -> str:
    url = clean_address(value)
    write_json(_file(settings), {"url": url})
    return url


def screen_link(address: str, device_id: str) -> str:
    return f"{address}?open=screens/{quote(device_id, safe='')}/choose"


@lru_cache(maxsize=32)
def _render(panel_id: str, portrait: bool, name: str, link: str) -> PanelRender:
    panel = PANELS[panel_id]
    image = start_image(name, link, resolution=panel["height"] // 300, portrait=portrait)
    return render_for(panel, image, photo=False, portrait=portrait)


def start_screen(settings: Settings, device: dict) -> PanelRender | None:
    """What this screen shows while it has no content; None when the app's address is not known yet, or when
    the screen is on its way out."""
    address = app_address(settings)
    if not address or device.get("removing"):
        return None
    portrait = device["settings"].get("orientation") == "portrait"
    return _render(panel_for(device)["id"], portrait, device["name"], screen_link(address, device["id"]))


def start_version(address: str | None, device: dict) -> str | None:
    """Changes when the picture would, so the app knows when to load it again."""
    if not address or device.get("removing"):
        return None
    key = f"{address}|{device['name']}|{device['settings'].get('orientation')}"
    return hashlib.sha256(key.encode()).hexdigest()[:8]
