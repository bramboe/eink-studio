"""Activity: what happened on each screen, newest first."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.activity import MAX_ENTRIES, record  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))

    def tearDown(self):
        self.tempdir.cleanup()

    def activity(self, device_id):
        r = self.client.get(f"/api/devices/{device_id}/activity")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_events_explain_what_happened(self):
        r = self.client.post("/api/devices", json={"kind": "simulator", "name": "Hall"})
        screen = r.json()
        item = next(d for d in self.client.get("/api/designs").json() if d.get("template") == "text")
        self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": item["id"]})
        for _ in range(3):
            self.client.post(f"/api/devices/{screen['id']}/refresh")
        self.client.post(f"/api/devices/{screen['id']}/press", json={"press": "double"})
        turned = {**self.client.get("/api/devices").json()[-1]["settings"], "orientation": "portrait"}
        self.assertEqual(
            self.client.put(f"/api/devices/{screen['id']}/settings", json=turned).status_code, 200
        )
        self.client.patch(f"/api/devices/{screen['id']}", json={"name": "Hallway"})

        entries = self.activity(screen["id"])
        kinds = [e["kind"] for e in entries]
        self.assertEqual(
            kinds, ["renamed", "shown", "settings", "press", "checkin", "shown", "shown", "added"]
        )
        self.assertEqual(entries[0]["name"], "Hallway")
        self.assertEqual(entries[1]["via"], {"turned": "portrait"})
        self.assertEqual(entries[2]["changes"], {"orientation": "portrait"})
        self.assertEqual(entries[3]["press"], "double")
        # Check-ins in a row are one entry (the press also wakes the screen).
        self.assertEqual(entries[4]["count"], 4)
        self.assertEqual(entries[5]["item"]["id"], item["id"])
        self.assertEqual(entries[5]["via"], {})
        # A new screen starts on the examples playlist, and says so.
        self.assertIn("playlist_id", entries[6]["via"])
        listed = next(d for d in self.client.get("/api/devices").json() if d["id"] == screen["id"])
        self.assertEqual(listed["activity_today"], 8)
        self.assertEqual(self.client.get("/api/devices/nope/activity").status_code, 404)

    def test_history_is_capped(self):
        for _ in range(MAX_ENTRIES + 20):
            record(self.settings, "simulator", "cleared")
        self.assertEqual(len(self.activity("simulator")), MAX_ENTRIES)


if __name__ == "__main__":
    unittest.main()
