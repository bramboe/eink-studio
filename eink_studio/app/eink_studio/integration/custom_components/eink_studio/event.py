"""Round button gestures from managed PicPak screens."""

from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr

from . import DOMAIN

# Not read back from the class below: Home Assistant turns its _attr_ names into properties.
PRESSES = ("single", "double", "long")


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entities = {}

    @callback
    def sync():
        for key in set(entities) - coordinator.data.keys():
            entities.pop(key)
        for key in coordinator.data.keys() - entities.keys():
            entity = ScreenButton(key, coordinator.data[key]["name"])
            entities[key] = entity
            async_add_entities([entity])

    @callback
    def pressed(event):
        data = event.data
        entity = entities.get(data.get("screen_id"))
        if entity is None or data.get("press") not in PRESSES:
            return
        registry = dr.async_get(hass)
        device = registry.async_get_device(identifiers={(DOMAIN, data["screen_id"])})
        if device is None:
            return
        entity.pressed(data)
        hass.bus.async_fire("eink_studio_button", {**data, "device_id": device.id})

    sync()
    entry.async_on_unload(coordinator.async_add_listener(sync))
    entry.async_on_unload(hass.bus.async_listen("eink_studio_press", pressed))


class ScreenButton(EventEntity):
    _attr_has_entity_name = True
    _attr_name = "Button"
    _attr_event_types = list(PRESSES)

    def __init__(self, screen_id, name):
        self._attr_unique_id = f"{screen_id}_button"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, screen_id)},
            "name": name,
            "manufacturer": "E-Ink Studio",
            "model": "Software simulator",
        }

    @callback
    def pressed(self, data):
        self._trigger_event(data["press"], {"action": data["action"], "pressed_at": data["pressed_at"]})
        self.async_write_ha_state()
