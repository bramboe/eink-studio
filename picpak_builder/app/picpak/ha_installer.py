"""Install the bundled HA integration in /homeassistant/custom_components (option 2).

Users only need to install PicPak Builder. After installation or
an update, the app displays a Home Assistant notice requesting one restart.

Safety:
- runs only when the install_integration option is enabled;
- touches only custom_components/picpak, and only when it
  is empty or contains a PicPak integration (manifest domain "picpak");
- writes to a temporary directory first, then swaps it into place.
"""

from __future__ import annotations

import json
import logging
import shutil
import socket
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .config import Settings

_LOGGER = logging.getLogger(__name__)

DOMAIN = "picpak"
BUNDLED = Path(__file__).parent / "integration" / "custom_components" / DOMAIN
APP_URL_FILE = "app_url.json"


def _write_app_url(target: Path, settings: Settings) -> None:
    """Record this app's internal URL so the config flow can default to it.

    The Supervisor hostname depends on the repository (for example
    `c05fdcf4-picpak-builder`), so a fixed default cannot be correct.
    """
    if not settings.supervisor_token:
        return
    data = json.dumps({"url": f"http://{socket.gethostname()}:8099"})
    path = target / APP_URL_FILE
    try:
        if not path.exists() or path.read_text(encoding="utf-8") != data:
            path.write_text(data, encoding="utf-8")
    except OSError:
        _LOGGER.warning("Could not record the app URL for the integration")


@dataclass
class InstallResult:
    status: str  # disabled | unavailable | up_to_date | installed | updated | refused | error
    bundled_version: str | None = None
    installed_version: str | None = None
    detail: str | None = None


def _manifest(path: Path) -> dict | None:
    try:
        return json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def bundled_version() -> str | None:
    manifest = _manifest(BUNDLED)
    return manifest.get("version") if manifest else None


def ensure_integration(settings: Settings) -> InstallResult:
    bundled = bundled_version()
    if not settings.install_integration:
        return InstallResult("disabled", bundled)
    if settings.ha_config_dir is None:
        return InstallResult("unavailable", bundled, detail="Home Assistant config directory is not mounted")

    target = settings.ha_config_dir / "custom_components" / DOMAIN
    current = _manifest(target) if target.exists() else None

    if target.exists() and any(target.iterdir()) and (current is None or current.get("domain") != DOMAIN):
        return InstallResult(
            "refused",
            bundled,
            detail=f"{target} already exists and is not the PicPak integration; no files were changed",
        )

    installed = current.get("version") if current else None
    if installed == bundled:
        _write_app_url(target, settings)
        return InstallResult("up_to_date", bundled, installed)

    try:
        staging = target.with_name(f".{DOMAIN}.new")
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(BUNDLED, staging, ignore=shutil.ignore_patterns("__pycache__"))
        if target.exists():
            shutil.rmtree(target)
        staging.rename(target)
        _write_app_url(target, settings)
    except OSError as err:
        _LOGGER.exception("Could not install integration")
        return InstallResult("error", bundled, installed, detail=str(err))

    status = "updated" if installed else "installed"
    _LOGGER.info("PicPak integration %s (%s -> %s)", status, installed, bundled)
    _notify_restart(settings, bundled, status)
    return InstallResult(status, bundled, installed)


def _notify_restart(settings: Settings, version: str | None, status: str) -> None:
    """Show a Home Assistant notice that one restart is required."""
    if not settings.supervisor_token:
        return
    verb = "updated" if status == "updated" else "installed"
    payload = json.dumps(
        {
            "notification_id": "picpak_builder_restart",
            "title": "PicPak Builder",
            "message": f"The PicPak integration was {verb} (version {version}). "
            "Restart Home Assistant once to activate it.",
        }
    ).encode()
    request = urllib.request.Request(
        "http://supervisor/core/api/services/persistent_notification/create",
        data=payload,
        headers={
            "Authorization": f"Bearer {settings.supervisor_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=10).close()
    except OSError:
        _LOGGER.warning("Could not create the restart notice in Home Assistant")
