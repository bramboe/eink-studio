"""Take over the data of PicPak Builder, the app's earlier name.

E-Ink Studio is a new Home Assistant app (a new slug), so it starts with an empty /data. The last
PicPak Builder release copies its data to a folder in the Home Assistant config directory on every
start; on its first start E-Ink Studio copies that into its own data directory, once.
"""

from __future__ import annotations

import logging
import shutil

from .config import Settings

_LOGGER = logging.getLogger(__name__)
MOVE_DIR = ".eink_studio_move"
MARKER = ".moved_from_picpak_builder"


def import_moved_data(settings: Settings) -> bool:
    """Copy the moved data in on the first start. True when data was taken over."""
    if settings.ha_config_dir is None:
        return False
    source, marker = settings.ha_config_dir / MOVE_DIR, settings.data_dir / MARKER
    if marker.exists() or not source.is_dir():
        return False
    try:
        shutil.copytree(source, settings.data_dir, dirs_exist_ok=True)
        marker.write_text("PicPak Builder data taken over\n", encoding="utf-8")
        source.rename(source.with_name(MOVE_DIR + ".done"))
        _LOGGER.info("Took over the data of PicPak Builder from %s", source)
        return True
    except OSError:
        _LOGGER.exception("Could not take over the data of PicPak Builder")
        return False
