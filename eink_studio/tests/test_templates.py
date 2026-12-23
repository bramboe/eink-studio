"""Smoke coverage for all built-in layouts and their packed output."""

from __future__ import annotations

import sys
from pathlib import Path
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.render import FRAME_BYTES, render_flat, render_rgb  # noqa: E402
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
