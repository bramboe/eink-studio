"""Hand the app's data over to E-Ink Studio, the app's new name.

E-Ink Studio is a new Home Assistant app (a new slug), so it starts with an empty /data and cannot read
this app's data. On every start this app copies its data to a folder in the Home Assistant config
directory; E-Ink Studio takes it over on its first start.
"""

from __future__ import annotations

import logging
import shutil

from .config import Settings

_LOGGER = logging.getLogger(__name__)
MOVE_DIR = ".eink_studio_move"


def export_for_move(settings: Settings) -> None:
    if not settings.is_ha_app or settings.ha_config_dir is None:
        return
    target = settings.ha_config_dir / MOVE_DIR
    staging = target.with_name(MOVE_DIR + ".new")
    try:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(
            settings.data_dir, staging, ignore=shutil.ignore_patterns("options.json", "__pycache__")
        )
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
        _LOGGER.info("Data copied to %s for E-Ink Studio", target)
    except OSError:
        _LOGGER.exception("Could not copy data for E-Ink Studio")
