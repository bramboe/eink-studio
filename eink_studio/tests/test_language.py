"""The words that items add by themselves, in the language chosen in Settings."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.ha_client import _BINARY_WORDS  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.render import words  # noqa: E402
from eink_studio.render.templates import _CONDITIONS, _condition, create_template  # noqa: E402

CONDITIONS = """clear-night cloudy exceptional fog hail lightning lightning-rainy partlycloudy pouring rainy snowy
snowy-rainy sunny windy windy-variant""".split()


class LanguageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(words.use_language, "en")
        self.settings = Settings(
            data_dir=Path(folder.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))

    def item(self, template, **values):
        reply = self.client.post(
            "/api/designs/template",
            data={"name": "Item", "template_id": template, "values": json.dumps(values)},
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["id"]

    def drawn(self, item):
        return (self.settings.data_dir / "designs" / item / "frame.bin").read_bytes()

    def test_every_word_has_a_translation(self):
        used = set()
        for path in (APP / "eink_studio/render").glob("*.py"):
            used |= set(re.findall(r'\bword\(\s*"([^"]+)"', path.read_text(encoding="utf-8")))
        self.assertGreater(len(used), 12)
        self.assertEqual(used - words._DUTCH.keys(), set())
        shown = {text for pair in _BINARY_WORDS.values() for text in pair} | {"On", "Off"}
        self.assertEqual(shown - words._DUTCH_SENSORS.keys(), set())
        words.use_language("nl")
        for state in CONDITIONS:
            english = _CONDITIONS.get(state, state.capitalize())
            self.assertIn(english, words._DUTCH)
            self.assertEqual(_condition(state), words._DUTCH[english])

    def test_days_and_months(self):
        day = date(2026, 3, 4)
        self.assertEqual((words.weekday(day.weekday()), words.day_month(day)), ("Wed", "4 Mar"))
        words.use_language("nl")
        self.assertEqual((words.weekday(day.weekday()), words.day_month(day)), ("wo", "4 mrt"))
        self.assertEqual([words.when(t) for t in ("Today", "Sat", "15:00")], ["Vandaag", "za", "15:00"])

    def test_choosing_a_language_draws_what_is_on_the_screens_again(self):
        menu = self.item("weekly_menu", title="Weekly menu", days="Soup\nRice")
        note = self.item("text", text="No events")
        both = self.item("combo", first=menu, second=note)
        before = {item: self.drawn(item) for item in (menu, note, both)}
        self.client.post("/api/devices/simulator/show", json={"item_id": both})
        self.assertEqual(self.client.get("/api/settings/language").json()["screens"], "en")
        reply = self.client.put("/api/settings/language", json={"screens": "nl"})
        self.assertEqual(reply.json(), {"screens": "nl"})
        self.assertNotEqual(self.drawn(menu), before[menu])
        self.assertNotEqual(self.drawn(both), before[both])
        self.assertEqual(self.drawn(note), before[note])  # someone wrote that
        self.assertEqual(self.client.get("/api/devices/simulator/frame").content, self.drawn(both))
        saved = json.loads((self.settings.data_dir / "designs" / menu / "design.json").read_text())
        self.assertEqual(saved["config"]["title"], "Weekly menu")
        # It is still chosen after a restart, and the way back gives the same picture.
        words.use_language("en")
        create_app(self.settings)
        self.assertEqual(words.chosen_language(), "nl")
        self.client.put("/api/settings/language", json={"screens": "en"})
        self.assertEqual(self.drawn(menu), before[menu])

    def test_an_unknown_language_changes_nothing(self):
        for wrong in ("xx", None, ["nl"], {}):
            self.assertEqual(
                self.client.put("/api/settings/language", json={"screens": wrong}).status_code, 422
            )
        self.assertEqual(self.client.get("/api/settings/language").json()["screens"], "en")

    def test_a_note_keeps_the_language_it_names(self):
        def note(**more):
            content = json.dumps({"date": "2026-03-04", "days": [["Soup", ""]] * 7})
            return create_template("obsidian", {"layout": "week", "content": content, **more}).tobytes()

        english, named = note(), note(language="en")
        self.assertEqual(english, named)
        words.use_language("nl")
        self.assertNotEqual(note(), english)
        self.assertEqual(note(language="en"), named)


if __name__ == "__main__":
    unittest.main()
