"""A screen's device in Home Assistant, in versions with and without the lookup per config entry."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SOURCE = (
    Path(__file__).resolve().parents[1]
    / "app/eink_studio/integration/custom_components/eink_studio/devices.py"
)
ENTRY = types.SimpleNamespace(entry_id="entry")
DEVICE = types.SimpleNamespace(id="device-1")


def load():
    package = types.ModuleType("devices_under_test")
    package.__path__, package.DOMAIN = [], "eink_studio"
    with patch.dict(sys.modules, {"devices_under_test": package}):
        spec = importlib.util.spec_from_file_location("devices_under_test.devices", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.devices = load()
        self.new = Mock(spec=["async_get_device_by_identifier", "async_remove_device"])
        self.new.async_get_device_by_identifier.return_value = DEVICE
        self.old = Mock(spec=["async_get_device", "async_update_device"])
        self.old.async_get_device.return_value = DEVICE

    def test_finds_the_device(self):
        self.assertIs(self.devices.find_device(self.new, ENTRY, "wall"), DEVICE)
        self.new.async_get_device_by_identifier.assert_called_once_with(("eink_studio", "wall"), "entry")
        self.assertIs(self.devices.find_device(self.old, ENTRY, "wall"), DEVICE)
        self.old.async_get_device.assert_called_once_with(identifiers={("eink_studio", "wall")})

    def test_removes_the_device(self):
        self.devices.remove_device(self.new, ENTRY, "wall")
        self.new.async_remove_device.assert_called_once_with("device-1")
        self.devices.remove_device(self.old, ENTRY, "wall")
        self.old.async_update_device.assert_called_once_with("device-1", remove_config_entry_id="entry")

    def test_a_device_that_is_gone(self):
        self.new.async_get_device_by_identifier.return_value = None
        self.devices.remove_device(self.new, ENTRY, "wall")
        self.new.async_remove_device.assert_not_called()


if __name__ == "__main__":
    unittest.main()
