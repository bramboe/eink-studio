"""What Home Assistant gets to know of a screen: only what there is to tell, from the moment there is."""

import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "app/eink_studio/integration/custom_components/eink_studio"
FRAME = {"name": "Wall", "firmware": {"mode": "wifi", "version": "0.1.13"}, "charging": None}


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    @property
    def available(self):
        return True

    def _handle_coordinator_update(self):
        self.written = True


def load(name, **fakes):
    """One file of the integration, with stand-ins for the parts of Home Assistant it uses."""
    modules = {}
    for path, content in fakes.items():
        parts = ("homeassistant." + path.replace("__", ".")).split(".")
        for end in range(1, len(parts) + 1):
            modules.setdefault(".".join(parts[:end]), types.ModuleType(".".join(parts[:end])))
        vars(modules[".".join(parts)]).update(content)
    package = types.ModuleType("entities_under_test")
    package.__path__, package.DOMAIN = [str(SOURCE)], "eink_studio"
    with patch.dict(sys.modules, {**modules, "entities_under_test": package}):
        spec = importlib.util.spec_from_file_location("entities_under_test." + name, SOURCE / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class Entities(unittest.TestCase):
    def setUp(self):
        self.made, self.listeners = [], []
        self.coordinator = types.SimpleNamespace(
            data={"sim": {"name": "Kitchen"}, "wall": dict(FRAME)}, async_add_listener=self.listeners.append
        )
        self.entry = types.SimpleNamespace(entry_id="entry", async_on_unload=lambda f: None)
        self.hass = types.SimpleNamespace(data={"eink_studio": {"entry": self.coordinator}})

    def start(self, module):
        asyncio.run(module.async_setup_entry(self.hass, self.entry, self.made.extend))

    def news(self, screen_id, **changes):
        self.coordinator.data[screen_id] = {**self.coordinator.data.get(screen_id, FRAME), **changes}
        for listener in self.listeners:
            listener()

    def test_charging_comes_when_the_frame_can_tell(self):
        parts = {
            "components__binary_sensor": {
                "BinarySensorEntity": object,
                "BinarySensorDeviceClass": types.SimpleNamespace(BATTERY_CHARGING="battery_charging"),
            },
            "const": {"EntityCategory": types.SimpleNamespace(DIAGNOSTIC="diagnostic")},
            "helpers__update_coordinator": {"CoordinatorEntity": CoordinatorEntity},
        }
        self.start(load("binary_sensor", **parts))
        self.assertEqual(self.made, [])
        self.news("sim", charging=True)  # not a real frame
        self.assertEqual(self.made, [])
        self.news("wall", charging=False)
        self.news("wall", charging=True)
        self.assertEqual(len(self.made), 1)
        self.assertTrue(self.made[0].is_on)
        self.assertEqual(self.made[0]._attr_device_info["model"], "PicPak 4.2″")
        self.assertEqual(self.made[0]._attr_device_info["sw_version"], "0.1.13")
        # Removed and added again: it needs a new entity.
        del self.coordinator.data["wall"]
        self.news("sim")
        self.news("wall", charging=False)
        self.assertEqual(len(self.made), 2)

    def test_a_picture_is_new_only_when_the_panel_is(self):
        class HomeAssistantError(Exception):
            pass

        class ImageEntity:
            def __init__(self, hass):
                self.hass = hass

        parts = {
            "components__image": {"ImageEntity": ImageEntity},
            "core": {"callback": lambda function: function},
            "exceptions": {"HomeAssistantError": HomeAssistantError},
            "helpers__update_coordinator": {"CoordinatorEntity": CoordinatorEntity},
            "util": {"dt": types.SimpleNamespace(parse_datetime=lambda text: text, utcnow=lambda: "now")},
        }
        self.start(load("image", **parts))
        picture = next(e for e in self.made if e._screen_id == "wall")
        self.assertFalse(picture.available)
        self.news("wall", on_panel={"etag": "a", "screen": None, "at": "08:00"})
        picture._handle_coordinator_update()
        self.assertTrue(picture.available)
        self.assertEqual(picture._attr_image_last_updated, "08:00")
        self.news("wall", on_panel={"etag": "a", "screen": None, "at": "08:30"})
        picture._handle_coordinator_update()  # the same picture, seen again
        self.assertEqual(picture._attr_image_last_updated, "08:00")
        self.news("wall", on_panel={"etag": None, "screen": "charging", "at": "09:00"})
        picture._handle_coordinator_update()
        self.assertEqual(picture._attr_image_last_updated, "09:00")

        async def gone(screen_id):
            raise HomeAssistantError

        self.coordinator.api = types.SimpleNamespace(async_panel_image=gone)
        self.assertIsNone(asyncio.run(picture.async_image()))


if __name__ == "__main__":
    unittest.main()
