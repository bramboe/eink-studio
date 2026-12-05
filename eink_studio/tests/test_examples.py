"""Example items: generic standalone, from Home Assistant in app mode, only once automatically."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402


def _settings(folder: str, token: str | None) -> Settings:
    return Settings(
        data_dir=Path(folder),
        log_level="error",
        install_integration=False,
        supervisor_token=token,
        ha_config_dir=None,
    )


class StandaloneExampleTests(unittest.TestCase):
    def test_empty_library_gets_generic_examples_once(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            TestClient(create_app(_settings(folder, None))) as client,
        ):
            items = client.get("/api/designs").json()
            self.assertEqual(
                {item["template"] for item in items},
                {"text", "agenda", "reminders", "weekly_menu", "notification"},
            )
            playlists = client.get("/api/playlists").json()
            self.assertEqual([pl["name"] for pl in playlists], ["Examples"])
            self.assertEqual(len(playlists[0]["design_ids"]), 4)  # the notification stays out
            devices = client.get("/api/devices").json()
            self.assertTrue(
                devices
                and all((d.get("assignment") or {}).get("playlist_id") == playlists[0]["id"] for d in devices)
            )
            self.assertTrue(all(d["current_item"] for d in devices))
            for item in items:
                client.delete(f"/api/designs/{item['id']}")
            self.assertEqual(client.get("/api/designs").json(), [])  # not filled a second time
            self.assertEqual(client.get("/api/rules").json(), [])  # the example rule went with its item
            added = client.post("/api/library/examples").json()
            self.assertEqual(len(added), 5)
            later = [pl for pl in client.get("/api/playlists").json() if pl["name"] == "Examples"][-1]
            self.assertEqual(later["target_device_ids"], [])  # added later: plays nowhere until you choose

    def test_illustrated_items_have_a_clean_original(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            TestClient(create_app(_settings(folder, None))) as client,
        ):
            items = client.get("/api/designs").json()
            self.assertTrue(items and all(item["has_original"] for item in items))
            response = client.get(f"/api/designs/{items[0]['id']}/original")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["content-type"], "image/png")

    def test_rules_start_with_an_example_that_is_switched_off(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            TestClient(create_app(_settings(folder, None))) as client,
        ):
            items = {item["id"]: item for item in client.get("/api/designs").json()}
            rules = client.get("/api/rules").json()
            self.assertEqual(len(rules), 1)
            rule = rules[0]
            self.assertEqual(rule["trigger"], {"type": "time", "at": "07:30"})  # standalone: no HA states
            self.assertFalse(rule["enabled"])
            self.assertTrue(rule["example"])
            self.assertEqual(items[rule["design_id"]]["template"], "agenda")
            self.assertEqual(rule["target_device_ids"], [d["id"] for d in client.get("/api/devices").json()])
            client.delete(f"/api/rules/{rule['id']}")
            self.assertEqual(client.get("/api/rules").json(), [])  # not added a second time
            self.assertEqual(client.post("/api/rules/example").status_code, 201)
            self.assertEqual(len(client.get("/api/rules").json()), 1)


STATES = [
    {
        "entity_id": "sensor.garden",
        "state": "6.37",
        "attributes": {
            "friendly_name": "Garden temperature",
            "unit_of_measurement": "°C",
            "device_class": "temperature",
        },
    },
    {"entity_id": "calendar.family", "state": "off", "attributes": {"friendly_name": "Family"}},
    {"entity_id": "todo.shopping_list", "state": "2", "attributes": {"friendly_name": "Shopping"}},
    {
        "entity_id": "binary_sensor.back_window",
        "state": "off",
        "attributes": {"friendly_name": "Back window", "device_class": "window"},
    },
    {
        "entity_id": "binary_sensor.front_door",
        "state": "off",
        "attributes": {"friendly_name": "Front door", "device_class": "door"},
    },
]


async def _fake_get(settings, endpoint, query=None):
    if endpoint == "states":
        return STATES
    if endpoint == "config":
        return {"location_name": "Paradise"}
    if endpoint.startswith("calendars/"):
        return [{"start": {"dateTime": "2026-12-01T16:00:00+01:00"}, "summary": "Swimming"}]
    return next(item for item in STATES if item["entity_id"] == endpoint.split("/", 1)[1])


class HomeAssistantExampleTests(unittest.TestCase):
    def test_examples_come_from_the_users_home_assistant(self):
        patches = [
            patch("eink_studio.main.ensure_integration"),
            patch("eink_studio.ha_client._ha_api_get", side_effect=_fake_get),
            patch("eink_studio.ha_client._ha_template", AsyncMock(return_value="sensor.garden\tGarden\n")),
            patch(
                "eink_studio.ha_client._ha_api_post",
                AsyncMock(
                    return_value={
                        "service_response": {
                            "todo.shopping_list": {"items": [{"summary": "Milk", "status": "needs_action"}]}
                        }
                    }
                ),
            ),
        ]
        for item in patches:
            item.start()
        try:
            with (
                tempfile.TemporaryDirectory() as folder,
                TestClient(create_app(_settings(folder, "test"))) as client,
            ):
                items = {item["template"]: item for item in client.get("/api/designs").json()}
                self.assertEqual(items["text"]["name"], "Welcome to Paradise")
                self.assertEqual(items["sensor"]["source_refresh"]["sensor_entity"], "sensor.garden")
                self.assertEqual(items["agenda"]["name"], "Family")
                self.assertEqual(items["reminders"]["config"]["items"], "Milk")
                self.assertIn("weekly_menu", items)
                rule = client.get("/api/rules").json()[0]
                self.assertEqual(
                    rule["trigger"],
                    {"type": "state", "entity_id": "binary_sensor.front_door", "to_state": "on"},
                )
                self.assertEqual(rule["duration"], "until_change")
                self.assertFalse(rule["enabled"])
        finally:
            for item in patches:
                item.stop()


if __name__ == "__main__":
    unittest.main()
