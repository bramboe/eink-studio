"""The AI box: the key stays private, and only checked proposals reach the editor."""

from __future__ import annotations

import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import ai  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402


class ParseTests(unittest.TestCase):
    screens = {"a1": "Kitchen", "b2": "Hallway"}

    def test_keeps_known_fields_and_screens(self):
        raw = (
            '{"kind": "reminders", "name": "Shopping", "screens": ["kitchen", "Attic"], "when": "daily", "at": "07:30",'
            ' "values": [{"key": "items", "value": "Milk\\nEggs"}, {"key": "header_colour", "value": "red"}]}'
        )
        result = ai.parse_answer(raw, self.screens, ha=False)
        self.assertEqual(result["kind"], "reminders")
        self.assertEqual(result["values"], {"items": "Milk\nEggs"})
        self.assertEqual(result["screen_ids"], ["a1"])
        self.assertEqual((result["when"], result["at"]), ("daily", "07:30"))

    def test_rejects_unknown_kinds_and_bad_times(self):
        with self.assertRaises(ai.AiError):
            ai.parse_answer({"kind": "rocket"}, self.screens, ha=False)
        with self.assertRaises(ai.AiError):
            ai.parse_answer({"kind": "sensor"}, self.screens, ha=False)
        result = ai.parse_answer(
            {"kind": "text", "when": "daily", "at": "25:99", "values": {"text": "Hi"}}, self.screens, ha=False
        )
        self.assertEqual((result["when"], result["at"], result["values"]), ("now", "", {"text": "Hi"}))

    def test_reads_json_wrapped_in_prose(self):
        result = ai.parse_answer(
            'Sure! {"kind": "text", "name": "Hi", "values": []} Done.', self.screens, ha=False
        )
        self.assertEqual(result["name"], "Hi")


class ApiTests(unittest.TestCase):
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
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    def test_key_is_saved_privately_and_never_returned(self):
        self.assertFalse(self.client.get("/api/ai/status").json()["available"])
        self.assertEqual(self.client.post("/api/ai/interpret", json={"prompt": "Hello"}).status_code, 409)
        saved = self.client.put("/api/ai/settings", json={"provider": "anthropic", "api_key": "sk-test-123"})
        self.assertEqual(saved.status_code, 200)
        self.assertNotIn("sk-test-123", saved.text)
        status = self.client.get("/api/ai/status")
        self.assertEqual(status.json()["source"], "own_key")
        self.assertNotIn("sk-test-123", status.text)
        mode = stat.S_IMODE((Path(self.tempdir.name) / "ai.json").stat().st_mode)
        self.assertEqual(mode, 0o600)
        # An empty key keeps the saved one when only the model changes.
        self.client.put(
            "/api/ai/settings", json={"provider": "anthropic", "api_key": "", "model": "claude-sonnet-5-5"}
        )
        self.assertEqual(ai.load_config(Path(self.tempdir.name))["api_key"], "sk-test-123")
        self.assertEqual(self.client.delete("/api/ai/settings").status_code, 204)
        self.assertFalse(self.client.get("/api/ai/status").json()["available"])

    def test_interpret_uses_the_saved_key_and_checks_the_answer(self):
        self.client.put("/api/ai/settings", json={"provider": "openai", "api_key": "sk-x"})
        screen = self.client.get("/api/devices").json()[0]
        answer = f'{{"kind": "text", "name": "Welcome", "screens": ["{screen["name"]}"], "when": "for_now", "at": "", "values": [{{"key": "text", "value": "Welcome home"}}]}}'
        with patch.object(ai, "ask_provider", return_value=answer) as asked:
            r = self.client.post(
                "/api/ai/interpret", json={"prompt": "Welcome home on the screen", "kind": "text"}
            )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["screen_ids"], [screen["id"]])
        self.assertEqual(r.json()["when"], "for_now")
        self.assertIn(screen["name"], asked.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
