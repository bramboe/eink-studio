"""Deleted items can come back for thirty days, with what went along."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio import item_bin  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402


class BinTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.settings = Settings(
            data_dir=self.data,
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))
        self.one, self.two, self.three = (self.item(name) for name in ("One", "Two", "Three"))

    def item(self, name, template="text", **values):
        values = json.dumps(values or {"text": name})
        data = {"name": name, "template_id": template, "values": values}
        return self.ok(self.client.post("/api/designs/template", data=data), 201)["id"]

    def ok(self, reply, status=200):
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json() if reply.content else None

    def get(self, what):
        return self.ok(self.client.get(f"/api/{what}"))

    def ids(self, what):
        return {entry["id"] for entry in self.get(what)}

    def playlist(self, *items, **more):
        payload = {"name": "List", "design_ids": list(items), "interval_seconds": 600, **more}
        return self.ok(self.client.post("/api/playlists", json=payload), 201)["id"]

    def rule(self, item, at="18:00", **more):
        payload = {"name": "Rule", "design_id": item, "trigger": {"type": "time", "at": at}, **more}
        return self.ok(self.client.post("/api/rules", json=payload), 201)

    def delete(self, item):
        self.ok(self.client.delete(f"/api/designs/{item}"), 204)

    def restore(self, item):
        return self.ok(self.client.post(f"/api/bin/{item}/restore"))

    def simulator(self):
        return next(device for device in self.get("devices") if device["id"] == "simulator")

    def files(self, item):
        root = self.data / "designs" / item
        return {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}

    def test_everything_comes_back_the_way_it_was(self):
        both = self.item("Both", "combo", first=self.one, second=self.two)
        own = {self.two: {"seconds": 1800}}
        mixed = self.playlist(self.one, self.two, both, self.three, item_settings=own)
        alone = self.playlist(self.two)
        assign = {"device_ids": ["simulator"], "assignment": {"type": "playlist", "playlist_id": alone}}
        self.ok(self.client.post("/api/devices/assign", json=assign))
        rules = [self.rule(self.two), self.rule(both), self.rule(self.one)]
        before = {what: self.get(what) for what in ("playlists", "rules")}
        files, screen = {item: self.files(item) for item in (self.two, both)}, self.simulator()
        self.delete(self.two)
        self.assertEqual(self.ids("designs"), {self.one, self.three})
        self.assertEqual(self.ids("playlists"), {mixed})
        self.assertEqual(self.ids("rules"), {rules[2]["id"]})
        self.assertIsNone(self.simulator()["assignment"])

        (deleted,) = self.get("bin")
        self.assertEqual((deleted["id"], deleted["name"], deleted["type"]), (self.two, "Two", "text"))
        self.assertEqual(deleted["days_left"], 30)
        self.assertTrue(self.client.get(f"/api/bin/{self.two}/picture").content.startswith(b"\x89PNG"))
        self.assertEqual(self.restore(self.two)["name"], "Two")
        self.assertEqual({item: self.files(item) for item in files}, files)
        for what, key in (("playlists", "design_ids"), ("playlists", "item_settings"), ("rules", "trigger")):
            self.assertEqual(
                {entry["id"]: entry[key] for entry in self.get(what)},
                {entry["id"]: entry[key] for entry in before[what]},
            )
        self.assertEqual(self.simulator()["assignment"], screen["assignment"])
        self.assertEqual(self.get("bin"), [])
        self.assertEqual(self.client.post(f"/api/bin/{self.two}/restore").status_code, 404)

    def test_a_combination_waits_for_its_other_half(self):
        both = self.item("Both", "combo", first=self.one, second=self.two)
        rule = self.rule(both)["id"]
        listed = self.playlist(self.three, both)
        self.delete(self.one)
        self.delete(self.two)
        self.restore(self.one)
        self.assertEqual(self.ids("designs"), {self.one, self.three})
        self.assertEqual(self.ids("rules"), set())
        self.restore(self.two)
        self.assertEqual(self.ids("designs"), {self.one, self.two, self.three, both})
        self.assertEqual(self.ids("rules"), {rule})
        self.assertEqual(self.get("playlists")[0]["design_ids"], [self.three, both])
        self.assertEqual(self.get("playlists")[0]["id"], listed)

    def test_what_was_changed_since_stays_changed(self):
        listed, alone = self.playlist(self.one, self.two), self.playlist(self.one)
        assign = {"device_ids": ["simulator"], "assignment": {"type": "playlist", "playlist_id": alone}}
        self.ok(self.client.post("/api/devices/assign", json=assign))
        self.delete(self.one)
        self.ok(self.client.delete(f"/api/playlists/{listed}"), 204)
        self.ok(self.client.post("/api/devices/simulator/show", json={"item_id": self.three}))
        self.restore(self.one)
        self.assertEqual(self.ids("playlists"), {alone})
        self.assertEqual(self.simulator()["assignment"]["item_id"], self.three)
        self.assertEqual(self.simulator()["current_item"]["id"], self.three)

    def test_a_restored_rule_does_not_start_for_a_time_that_has_passed(self):
        from eink_studio.scheduler import _due_since

        now = datetime.now().astimezone()
        rule = self.rule(self.one, at=(now - timedelta(minutes=3)).strftime("%H:%M"))
        self.delete(self.one)
        self.restore(self.one)
        (back,) = self.get("rules")
        self.assertEqual(back["id"], rule["id"])
        self.assertIsNone(_due_since(self.settings, back, now))

    def test_after_thirty_days_or_on_request_it_is_gone_for_good(self):
        for item in (self.one, self.two, self.three):
            self.delete(item)
        self.assertEqual([entry["id"] for entry in self.get("bin")], [self.three, self.two, self.one])
        self.ok(self.client.delete(f"/api/bin/{self.one}"), 204)
        now = datetime.now().astimezone()
        item_bin.empty_old(self.settings, now + timedelta(days=29))
        self.assertEqual(self.ids("bin"), {self.two, self.three})
        path = self.data / "bin" / self.two / "bin.json"
        entry = json.loads(path.read_text())
        entry["deleted_at"] = (now - timedelta(days=31)).isoformat()
        path.write_text(json.dumps(entry))
        self.assertEqual(self.ids("bin"), {self.three})
        self.ok(self.client.delete("/api/bin"), 204)
        self.assertEqual((self.get("bin"), list((self.data / "bin").iterdir())), ([], []))

    def test_only_items_in_the_bin_can_be_reached(self):
        for wrong in (self.one, "..", "%2e%2e%2fdesigns", "x" * 32):
            self.assertIn(self.client.delete(f"/api/bin/{wrong}").status_code, (404, 405))
            self.assertIn(self.client.post(f"/api/bin/{wrong}/restore").status_code, (404, 405))
        self.assertIn(self.one, self.ids("designs"))

    def test_deleting_that_broke_off_can_be_done_again(self):
        both = self.item("Both", "combo", first=self.one, second=self.two)
        rule = self.rule(self.one)["id"]
        real = item_bin._move

        def breaks(settings, item, start, end):
            if item == self.one:
                raise OSError("full")
            real(settings, item, start, end)

        with patch.object(item_bin, "_move", breaks), self.assertRaises(OSError):
            item_bin.delete_item(self.settings, self.one)
        self.assertEqual(self.get("bin"), [])
        self.assertIn(self.one, self.ids("designs"))
        self.delete(self.one)
        self.restore(self.one)
        self.assertLessEqual({self.one, both}, self.ids("designs"))
        self.assertEqual(self.ids("rules"), {rule})


if __name__ == "__main__":
    unittest.main()
