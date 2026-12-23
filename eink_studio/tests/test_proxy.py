"""The name and area of the Bluetooth proxy that hears a frame, with Home Assistant's registries faked."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace as Fake
from unittest.mock import patch

PROXY = Path(__file__).parents[1] / "app/eink_studio/integration/custom_components/eink_studio/proxy.py"
RADIO = "02:00:00:00:3A:82"  # not the address the proxy itself is known by


def device(id, name, area_id=None, name_by_user=None, via_device_id=None):
    return Fake(id=id, name=name, area_id=area_id, name_by_user=name_by_user, via_device_id=via_device_id)


class ProxyTest(unittest.TestCase):
    def details(self, devices, data, source=RADIO):
        """`devices` maps a config entry to its devices, `data` is what the Bluetooth entry says of its source."""
        registry = Fake(
            async_get=lambda _hass: devices,
            async_entries_for_config_entry=lambda registry, entry_id: registry.get(entry_id, []),
        )
        areas = {"kitchen": Fake(id="kitchen", name="Kitchen"), "hall": Fake(id="hall", name="Hall")}
        area_registry = Fake(async_get=lambda _hass: Fake(async_get_area=areas.get))
        entries = {("bluetooth", RADIO): Fake(entry_id="radio", data=data)}
        hass = Fake(
            config_entries=Fake(
                async_entry_for_domain_unique_id=lambda domain, unique_id: entries.get((domain, unique_id))
            )
        )
        helpers = types.ModuleType("homeassistant.helpers")
        helpers.area_registry, helpers.device_registry = area_registry, registry
        fakes = {"homeassistant": types.ModuleType("homeassistant"), "homeassistant.helpers": helpers}
        with patch.dict(sys.modules, fakes):
            spec = importlib.util.spec_from_file_location("proxy_under_test", PROXY)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        found = module.proxy_details(hass, source)
        return found["proxy_name"], found["proxy_area"], found["proxy_area_name"]

    def test_the_proxy_itself_is_named_not_its_radio(self):
        devices = {
            "radio": [device("r", "esp32-proxy-003a80 (02:00:00:00:3A:82)", "hall")],
            "esphome": [
                device("child", "Button", via_device_id="p"),
                device("p", "Proxy", "kitchen", name_by_user="Kitchen proxy"),
            ],
        }
        data = {"source_config_entry_id": "esphome", "source_device_id": "p"}
        self.assertEqual(self.details(devices, data), ("Kitchen proxy", "kitchen", "Kitchen"))
        # The stored device can be one from before Home Assistant split its devices.
        data["source_device_id"] = "gone"
        self.assertEqual(self.details(devices, data), ("Kitchen proxy", "kitchen", "Kitchen"))

    def test_the_area_of_the_radio_counts_when_the_proxy_has_none(self):
        devices = {"radio": [device("r", "radio", "hall")], "esphome": [device("p", "Proxy")]}
        data = {"source_config_entry_id": "esphome", "source_device_id": "p"}
        self.assertEqual(self.details(devices, data), ("Proxy", "hall", "Hall"))

    def test_an_adapter_in_the_computer_itself(self):
        devices = {"radio": [device("r", "Intel adapter", "hall")]}
        self.assertEqual(self.details(devices, {}), ("Intel adapter", "hall", "Hall"))

    def test_unknown_things_stay_unknown(self):
        nothing = (None, None, None)
        self.assertEqual(self.details({}, {"source_config_entry_id": "esphome"}), nothing)
        self.assertEqual(self.details({}, {}, source="02:00:00:00:00:00"), nothing)
        removed = {"radio": [device("r", "Adapter", "removed area")]}
        self.assertEqual(self.details(removed, {}), ("Adapter", None, None))


if __name__ == "__main__":
    unittest.main()
