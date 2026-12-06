"""Drawings keep their full size, so a large screen gets them sharp, and a sheet of either shape fits any
screen without being cut off."""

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
from eink_studio.render.templates import create_template  # noqa: E402

GREY = (233, 233, 227)
RED = (164, 63, 55)


def _sheet(size) -> Image.Image:
    """A grey sheet with a thin red frame just inside every edge (lost if the drawing were cropped)."""
    image = Image.new("RGB", size, GREY)
    ImageDraw.Draw(image).rectangle((10, 10, size[0] - 11, size[1] - 11), outline=RED, width=6)
    return image


def _red(pixel) -> bool:
    return pixel[0] > pixel[1] + 60


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class DrawingTests(unittest.TestCase):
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

    def tearDown(self):
        self.tempdir.cleanup()

    def add_drawing(self, size, shape):
        r = self.client.post(
            "/api/designs/template",
            data={"name": "Sketch", "template_id": "drawing", "values": f'{{"shape": "{shape}"}}'},
            files={"file": ("drawing.png", _png(_sheet(size)), "image/png")},
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def add_screen(self, panel="picpak_42", orientation="landscape"):
        r = self.client.post(
            "/api/devices",
            json={"kind": "simulator", "name": "S", "panel": panel, "orientation": orientation},
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def shown(self, screen, item) -> Image.Image:
        self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": item["id"]})
        data = self.client.get(f"/api/devices/{screen['id']}/preview").content
        return Image.open(io.BytesIO(data)).convert("RGB")

    def test_portrait_sheet_is_never_cut_off(self):
        on_landscape = create_template("drawing", {}, _sheet((900, 1200)))
        self.assertEqual(on_landscape.size, (400, 300))
        # Centred on its own background: the red frame's sides are inside, the corners are background.
        self.assertEqual(on_landscape.getpixel((5, 150)), GREY)
        self.assertTrue(any(_red(on_landscape.getpixel((x, 150))) for x in range(85, 100)))
        on_portrait = create_template("drawing", {}, _sheet((900, 1200)), portrait=True)
        self.assertTrue(any(_red(on_portrait.getpixel((x, 200))) for x in range(0, 8)))

    def test_large_screen_gets_the_full_drawing(self):
        item = self.add_drawing((1200, 900), "landscape")
        preview = self.shown(self.add_screen("spectra6_133"), item)
        self.assertEqual(preview.size, (1600, 1200))
        # The 6 px frame of a 1200 px drawing is 8 px at 1600: drawn from the full drawing, not from 400×300
        # (where it would be 2 px and come out 8 px only as a blur).
        dark = sum(1 for x in range(30) if _red(preview.getpixel((x, 600))))
        self.assertGreaterEqual(dark, 7)

    def test_portrait_drawing_on_a_portrait_screen(self):
        item = self.add_drawing((900, 1200), "portrait")
        self.assertEqual(item["config"]["shape"], "portrait")
        preview = self.shown(self.add_screen(orientation="portrait"), item)
        self.assertEqual(preview.size, (300, 400))
        frame = self.client.get(f"/api/devices/{self.client.get('/api/devices').json()[-1]['id']}/frame")
        self.assertEqual(len(frame.content), 30000)

    def test_editing_keeps_the_full_drawing(self):
        item = self.add_drawing((1200, 900), "landscape")
        new = "data:image/png;base64," + base64.b64encode(_png(_sheet((900, 1200)))).decode()
        r = self.client.put(
            f"/api/designs/{item['id']}",
            json={"name": "Sketch", "config": {"objects": "[]", "shape": "portrait"}, "image": new},
        )
        self.assertEqual(r.status_code, 200, r.text)
        preview = self.shown(self.add_screen("spectra6_133", "portrait"), r.json())
        self.assertEqual(preview.size, (1200, 1600))
        self.assertTrue(_red(preview.getpixel((17, 800))))

    def test_blue_and_green_reach_six_colour_screens(self):
        # The drawing palette's blue and green: their own colours on a Spectra 6, black on a PicPak.
        sheet = Image.new("RGB", (1200, 900), GREY)
        sheet.paste((0x3D, 0x6F, 0xD6), (0, 0, 600, 900))
        sheet.paste((0x3F, 0x8F, 0x4E), (600, 0, 1200, 900))
        r = self.client.post(
            "/api/designs/template",
            data={"name": "Sea", "template_id": "drawing", "values": "{}"},
            files={"file": ("drawing.png", _png(sheet), "image/png")},
        )
        item = r.json()
        large = self.add_screen("spectra6_133")
        self.client.post(f"/api/devices/{large['id']}/show", json={"item_id": item["id"]})
        frame = self.client.get(f"/api/devices/{large['id']}/frame").content
        row = frame[600 * 800 : 601 * 800]
        self.assertEqual(row[100], 0x55)  # blue, blue
        self.assertEqual(row[700], 0x66)  # green, green
        small = self.shown(self.add_screen(), item)
        self.assertEqual(small.getpixel((100, 150)), small.getpixel((300, 150)))
        self.assertLess(sum(small.getpixel((100, 150))), 120)


if __name__ == "__main__":
    unittest.main()
