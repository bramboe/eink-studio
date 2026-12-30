"""Whether a frame is on a charger."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN
from .devices import add_when_ready, device_info, is_frame


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    add_when_ready(
        entry,
        coordinator,
        async_add_entities,
        [
            (
                "charging",
                # Firmware before 0.1.12 cannot tell.
                lambda screen: is_frame(screen) and screen.get("charging") is not None,
                lambda screen_id: ScreenCharging(coordinator, screen_id),
            )
        ],
    )


class ScreenCharging(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, screen_id):
        super().__init__(coordinator)
        self._screen_id = screen_id
        self._attr_unique_id = f"{screen_id}_charging"
        self._attr_device_info = device_info(screen_id, coordinator.data[screen_id])

    @property
    def is_on(self):
        return self.coordinator.data.get(self._screen_id, {}).get("charging")
