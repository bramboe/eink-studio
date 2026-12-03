"""Full styling (fonts, per-element colours) and hand-drawn items."""

from __future__ import annotations

import base64
import io
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.render.templates import create_template, font_catalog  # noqa: E402

YELLOW, RED, BLACK, WHITE = (255, 255, 0), (255, 0, 0), (0, 0, 0), (255, 255, 255)


class StyleTests(unittest.TestCase):
    def test_every_element_colour_can_be_chosen(self):
        image = create_template(
            "weekly_menu", {"header_colour": "red", "background_colour": "yellow", "highlight_today": "false"}
        )
        self.assertEqual(image.getpixel((2, 2)), RED)
        self.assertEqual(image.getpixel((2, 150)), YELLOW)

    def test_reminders_body_and_header_follow_choices(self):
        image = create_template(
            "reminders", {"header_colour": "black", "background_colour": "red", "items": ""}
        )
        self.assertEqual(image.getpixel((2, 2)), BLACK)
        self.assertEqual(image.getpixel((2, 200)), RED)

    def test_typeface_and_weight_change_the_rendering(self):
        catalog = font_catalog()
        if len(catalog["families"]) < 2:
            self.skipTest("needs at least two installed font families")
        first, second = catalog["families"][0]["name"], catalog["families"][-1]["name"]
        a = create_template("text", {"text": "Hello", "typeface": first}).tobytes()
        b = create_template("text", {"text": "Hello", "typeface": second}).tobytes()
        bold = create_template("text", {"text": "Hello", "typeface": first, "weight": "bold"}).tobytes()
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, bold)

    def test_dividers_are_off_by_default_and_can_be_switched_on(self):
        values = {"events": "One\nTwo\nThree"}
        plain = create_template("agenda", values)
        lined = create_template("agenda", {**values, "divider_colour": "red"})
        self.assertNotIn(RED, set(plain.crop((0, 60, 400, 300)).getdata()))
        self.assertIn(RED, set(lined.crop((0, 60, 400, 300)).getdata()))


class DrawingApiTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(settings))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    @staticmethod
    def _png(colour) -> bytes:
        image = Image.new("RGB", (400, 300), (233, 233, 227))
        ImageDraw.Draw(image).rectangle((100, 100, 300, 200), fill=colour)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def test_fonts_endpoint_lists_families_and_aliases(self):
        data = self.client.get("/api/fonts").json()
        self.assertIn("families", data)
        self.assertEqual(set(data["aliases"]), {"sans", "serif", "mono"})

    def test_create_and_edit_a_drawing(self):
        created = self.client.post(
            "/api/designs/template",
            data={"name": "Sketch", "template_id": "drawing", "values": "{}"},
            files={"file": ("drawing.png", self._png((164, 63, 55)), "image/png")},
        )
        self.assertEqual(created.status_code, 201, created.text)
        item = created.json()
        self.assertEqual(item["type"], "drawing")
        source = Image.open(io.BytesIO(self.client.get(f"/api/designs/{item['id']}/source").content)).convert(
            "RGB"
        )
        self.assertEqual(source.size, (400, 300))
        big = io.BytesIO()
        Image.new("RGB", (1200, 900), (164, 63, 55)).save(big, format="PNG")
        sharp = self.client.post(
            "/api/designs/template",
            data={"name": "Sharp", "template_id": "drawing", "values": "{}"},
            files={"file": ("drawing.png", big.getvalue(), "image/png")},
        ).json()
        kept = Image.open(io.BytesIO(self.client.get(f"/api/designs/{sharp['id']}/source").content))
        self.assertEqual(kept.size, (1200, 900))
        data_url = "data:image/png;base64," + base64.b64encode(self._png((202, 174, 62))).decode()
        edited = self.client.put(
            f"/api/designs/{item['id']}", json={"name": "Sketch", "config": {}, "image": data_url}
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        source = Image.open(io.BytesIO(self.client.get(f"/api/designs/{item['id']}/source").content)).convert(
            "RGB"
        )
        self.assertEqual(source.getpixel((200, 150)), (202, 174, 62))

    def test_only_drawings_accept_a_new_image(self):
        created = self.client.post(
            "/api/designs/template", data={"name": "Note", "template_id": "text", "values": "{}"}
        ).json()
        response = self.client.put(
            f"/api/designs/{created['id']}",
            json={"name": "Note", "config": {}, "image": "data:image/png;base64,AAAA"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
