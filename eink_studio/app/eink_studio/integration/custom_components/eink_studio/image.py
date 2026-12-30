"""The picture on each screen, for a dashboard or a notification."""

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .devices import add_when_ready, device_info


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    add_when_ready(
        entry,
        coordinator,
        async_add_entities,
        [("picture", lambda screen: True, lambda screen_id: ScreenPicture(hass, coordinator, screen_id))],
    )


def version_of(screen):
    """Changes when there is another picture on the panel. None: nothing to show yet."""
    panel = screen.get("on_panel")
    if panel:
        return f"{panel.get('etag')} {panel.get('screen')}"
    return screen.get("updated_at") or screen.get("start_image")


class ScreenPicture(CoordinatorEntity, ImageEntity):
    _attr_has_entity_name = True
    _attr_name = "Picture"
    _attr_content_type = "image/png"

    def __init__(self, hass, coordinator, screen_id):
        CoordinatorEntity.__init__(self, coordinator)
        ImageEntity.__init__(self, hass)
        self._screen_id = screen_id
        self._attr_unique_id = f"{screen_id}_picture"
        self._attr_device_info = device_info(screen_id, coordinator.data[screen_id])
        self._version = None
        self._look()

    def _look(self):
        screen = self.coordinator.data.get(self._screen_id, {})
        version = version_of(screen)
        if version == self._version:
            return
        self._version = version
        since = (screen.get("on_panel") or {}).get("at") or screen.get("updated_at")
        self._attr_image_last_updated = version and (
            (dt_util.parse_datetime(since) if since else None) or dt_util.utcnow()
        )

    @property
    def available(self):
        return super().available and self._version is not None

    @callback
    def _handle_coordinator_update(self):
        self._look()
        super()._handle_coordinator_update()

    async def async_image(self):
        try:
            return await self.coordinator.api.async_panel_image(self._screen_id)
        except HomeAssistantError:
            return None  # nothing on it that the app knows of
