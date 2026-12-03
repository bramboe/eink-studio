"""Core settings.

As a Home Assistant app, the core reads /data/options.json (provided by Supervisor).
Standalone mode reads environment variables. Data is stored in /data if it exists,
otherwise in ./data beside the working directory.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str
    install_integration: bool
    supervisor_token: str | None
    ha_config_dir: Path | None

    @property
    def is_ha_app(self) -> bool:
        """True when the core runs as a Home Assistant app (Supervisor is available)."""
        return self.supervisor_token is not None


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("EINK_STUDIO_DATA_DIR", "/data"))
    if not data_dir.exists():
        data_dir = Path.cwd() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    options: dict = {}
    options_file = data_dir / "options.json"
    if options_file.exists():
        try:
            options = json.loads(options_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            options = {}

    ha_config = Path("/homeassistant")
    return Settings(
        data_dir=data_dir,
        log_level=str(options.get("log_level", os.environ.get("EINK_STUDIO_LOG_LEVEL", "info"))),
        install_integration=bool(
            options.get(
                "install_integration",
                _env_bool("EINK_STUDIO_INSTALL_INTEGRATION", bool(os.environ.get("SUPERVISOR_TOKEN"))),
            )
        ),
        supervisor_token=os.environ.get("SUPERVISOR_TOKEN"),
        ha_config_dir=ha_config if ha_config.is_dir() else None,
    )
