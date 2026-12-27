"""A press on a frame's button, on its way from the app to Home Assistant."""

import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SOURCE = (
    Path(__file__).resolve().parents[1] / "app/eink_studio/integration/custom_components/eink_studio/event.py"
)
PRESS = {"screen_id": "wall", "press": "single", "action": "next_item", "pressed_at": "2026-12-24T10:30:15"}


class EventEntity:
    """As in Home Assistant, a class attribute with an _attr_ name reads as a property on the class itself."""

    def __init_subclass__(cls):
        types_of_event = cls._attr_event_types
        cls._attr_event_types = property(lambda self: types_of_event)

    def _trigger_event(self, kind, attributes):
        assert kind in self._attr_event_types
        self.last = (kind, attributes)

    def async_write_ha_state(self):
        self.written = True


def load():
    names = ["homeassistant", "homeassistant.components", "homeassistant.components.event"]
    names += ["homeassistant.core", "homeassistant.helpers", "homeassistant.helpers.device_registry"]
    fakes = {name: types.ModuleType(name) for name in names}
    fakes["homeassistant.components.event"].EventEntity = EventEntity
    fakes["homeassistant.core"].callback = lambda function: function
    registry = fakes["homeassistant.helpers.device_registry"]
    fakes["homeassistant.helpers"].device_registry = registry
    device = types.SimpleNamespace(id="device-1")
    registry.async_get = lambda hass: types.SimpleNamespace(
        async_get_device_by_identifier=lambda identifier, entry_id: device
    )
    package = types.ModuleType("button_under_test")
    package.__path__, package.DOMAIN = [str(SOURCE.parent)], "eink_studio"
    with patch.dict(sys.modules, {**fakes, "button_under_test": package}):
        spec = importlib.util.spec_from_file_location("button_under_test.event", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class ButtonTests(unittest.TestCase):
    def setUp(self):
        self.heard, self.fired, self.entities = {}, [], []
        bus = types.SimpleNamespace(
            async_listen=lambda name, action: self.heard.update({name: action}),
            async_fire=lambda name, data: self.fired.append((name, data)),
        )
        coordinator = types.SimpleNamespace(
            data={"wall": {"name": "Wall"}}, async_add_listener=lambda f: None
        )
        hass = types.SimpleNamespace(bus=bus, data={"eink_studio": {"entry": coordinator}})
        entry = types.SimpleNamespace(entry_id="entry", async_on_unload=lambda f: None)
        asyncio.run(load().async_setup_entry(hass, entry, self.entities.extend))

    def press(self, **changes):
        self.heard["eink_studio_press"](types.SimpleNamespace(data={**PRESS, **changes}))

    def test_each_press_reaches_home_assistant(self):
        for kind in ("single", "double", "long"):
            self.press(press=kind)
            self.assertEqual(self.entities[0].last[0], kind)
            self.assertTrue(self.entities[0].written)
            name, data = self.fired.pop()
            self.assertEqual(
                (name, data["press"], data["device_id"]), ("eink_studio_button", kind, "device-1")
            )

    def test_anything_else_is_left_alone(self):
        self.press(press="triple")
        self.press(screen_id="gone")
        self.assertEqual(self.fired, [])


if __name__ == "__main__":
    unittest.main()
