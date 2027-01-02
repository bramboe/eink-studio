"""Smoke coverage for all built-in layouts and their packed output."""

from __future__ import annotations

import sys
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.render import FRAME_BYTES, render_flat, render_rgb  # noqa: E402
from eink_studio.render import templates  # noqa: E402
from eink_studio.render.templates import TEMPLATE_SPECS, create_template  # noqa: E402


class TemplateTests(unittest.TestCase):
    def test_each_template_renders_to_panel_frame(self):
        values = {
            "photo_clock": {"time": "08:45"},
            "weather_calendar": {
                "location": "Home",
                "temperature": "17 C",
                "condition": "Sunny",
                "events": "Coffee",
            },
            "notification": {"title": "Test", "message": "A short test notification."},
            "energy": {"usage": "4.2", "target": "10", "date": "Vandaag"},
        }
        source = Image.new("RGB", (400, 300), (120, 90, 70))
        for spec in TEMPLATE_SPECS:
            if spec["id"] == "combo":  # needs two items: test_weather_combo.py
                continue
            with self.subTest(template=spec["id"]):
                canvas = create_template(
                    spec["id"], values.get(spec["id"], {}), source if spec["needs_image"] else None
                )
                self.assertEqual(canvas.size, (400, 300))
                result = (render_rgb if spec["type"] == "photo" else render_flat)(canvas.tobytes())
                self.assertEqual(len(result.frame), FRAME_BYTES)
                self.assertTrue(set(result.codes).issubset({0, 1, 2, 3}))

    def test_image_templates_require_source(self):
        for template_id in ("photo", "photo_clock"):
            with self.subTest(template=template_id), self.assertRaises(ValueError):
                create_template(template_id)

    def test_energy_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            create_template("energy", {"usage": "not-a-number", "target": "10"})
        with self.assertRaises(ValueError):
            create_template("energy", {"usage": "-1", "target": "10"})
        with self.assertRaises(ValueError):
            create_template("energy", {"usage": "4", "target": "0"})
        with self.assertRaises(ValueError):
            create_template("energy", {"usage": "inf", "target": "10"})


class LineBreakTests(unittest.TestCase):
    def drawn(self, template: str, values: dict) -> list[str]:
        """The lines of text that are put on the panel, from top to bottom."""
        with patch.object(templates, "_put", wraps=templates._put) as put:
            create_template(template, values)
        return [call.args[2] for call in put.call_args_list]

    def test_a_text_item_keeps_its_own_lines(self):
        for text in ("Milk\nBread", "Milk\r\nBread", "Milk\nBread\n"):
            with self.subTest(text=text):
                self.assertEqual(self.drawn("text", {"text": text}), ["Milk", "Bread"])
        self.assertEqual(self.drawn("text", {"text": "Milk\n\nBread"}), ["Milk", "", "Bread"])

    def test_more_lines_than_fit_run_on_so_nothing_is_lost(self):
        lines = ["Back door", "Attic window", "Shed"]
        two = self.drawn("notification", {"title": "Open", "subtitle": "\n".join(lines[:2])})
        self.assertEqual([line for line in two if line in lines], lines[:2])
        three = self.drawn("notification", {"title": "Open", "subtitle": "\n".join(lines)})
        self.assertIn(" ".join(lines), " ".join(three))

    def test_a_line_break_in_one_line_of_text_is_a_space(self):
        self.assertIn("To do today", self.drawn("reminders", {"list": "To do\ntoday", "items": "Milk"}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
