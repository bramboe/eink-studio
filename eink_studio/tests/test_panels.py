"""Screen profiles: a 13.3″ Spectra 6 screen gets its own sharp, six-colour render of every item."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.panels import PANELS, render_for  # noqa: E402
from eink_studio.render.templates import create_template  # noqa: E402

SPECTRA = PANELS["spectra6_133"]


def _photo(size=(2400, 1800)) -> bytes:
    image = Image.linear_gradient("L").convert("RGB").resize(size)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


class RenderTests(unittest.TestCase):
    def test_templates_draw_the_same_layout_sharper(self):
        values = {"list": "Shopping", "items": "Milk\nBread"}
        small = create_template("reminders", values)
        large = create_template("reminders", values, resolution=4)
        self.assertEqual(small.size, (400, 300))
        self.assertEqual(large.size, (1600, 1200))
        # The same picture, only four times larger: shrunk back it is nearly identical.
        shrunk = large.resize(small.size, Image.Resampling.BOX).convert("L")
        difference = sum(abs(a - b) for a, b in zip(shrunk.tobytes(), small.convert("L").tobytes()))
        self.assertLess(difference / (400 * 300), 12)

    def test_spectra_frame_uses_six_colour_codes(self):
        image = Image.new("RGB", (1600, 1200), (255, 255, 255))
        for i, colour in enumerate([(0, 0, 0), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0)]):
            image.paste(colour, (i * 320, 0, i * 320 + 320, 600))
        result = render_for(SPECTRA, image, photo=False)
        self.assertEqual(len(result.frame), 1600 * 1200 // 2)
        top_row = result.frame[:800]
        codes = {byte >> 4 for byte in top_row} | {byte & 0xF for byte in top_row}
        self.assertEqual(codes, {0x0, 0x2, 0x3, 0x5, 0x6})
        self.assertEqual(result.frame[-1], 0x11)  # white, white
        self.assertEqual(Image.open(io.BytesIO(result.preview)).size, (1600, 1200))

    def test_portrait_frame_is_the_upright_picture_turned(self):
        upright = Image.new("RGB", (1200, 1600), (255, 255, 255))
        upright.paste((0, 0, 0), (0, 0, 1200, 100))  # a black band along the top
        result = render_for(SPECTRA, upright, photo=False, portrait=True)
        self.assertEqual(len(result.frame), 1600 * 1200 // 2)
        # Turned a quarter: the top band becomes the panel's left columns.
        self.assertEqual(result.frame[0], 0x00)
        self.assertEqual(result.frame[799], 0x11)
        self.assertEqual(Image.open(io.BytesIO(result.preview)).size, (1200, 1600))

    def test_templates_lay_out_in_portrait(self):
        for template in ("weekly_menu", "notification", "agenda", "energy"):
            self.assertEqual(create_template(template, portrait=True).size, (300, 400), template)
        self.assertEqual(create_template("text", resolution=4, portrait=True).size, (1200, 1600))


class ApiTests(unittest.TestCase):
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
        self.data = Path(self.tempdir.name)

    def tearDown(self):
        self.tempdir.cleanup()

    def add_large_screen(self) -> dict:
        r = self.client.post(
            "/api/devices",
            json={"kind": "simulator", "name": "Study", "panel": "spectra6_133", "case_color": "red"},
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_large_screen_is_wifi_without_button(self):
        screen = self.add_large_screen()
        self.assertEqual(screen["panel"], "spectra6_133")
        self.assertEqual(screen["case_color"], "black")
        self.assertEqual(screen["settings"]["connection"], "wifi")
        self.assertEqual({g["action"] for g in screen["settings"]["button"].values()}, {"none"})
        info = self.client.get("/api/info").json()
        self.assertIn("spectra6_133", [p["id"] for p in info["panels"]])
        # Bluetooth is not something this panel has.
        bad = {**screen["settings"], "connection": "ble"}
        self.assertEqual(self.client.put(f"/api/devices/{screen['id']}/settings", json=bad).status_code, 422)
        good = {**screen["settings"], "checkin_minutes": 60}
        self.assertEqual(self.client.put(f"/api/devices/{screen['id']}/settings", json=good).status_code, 200)
        self.assertEqual(
            self.client.post("/api/devices", json={"name": "X", "panel": "nope"}).status_code, 422
        )

    def test_a_screen_checks_in_on_steps_of_five_minutes(self):
        screen = self.client.get("/api/devices").json()[0]
        url = f"/api/devices/{screen['id']}/settings"
        for minutes in (0, 7, 65):
            wrong = {**screen["settings"], "checkin_minutes": minutes}
            self.assertEqual(self.client.put(url, json=wrong).status_code, 422)
        for minutes in (*range(5, 61, 5), 180):
            saved = self.client.put(url, json={**screen["settings"], "checkin_minutes": minutes})
            self.assertEqual(saved.status_code, 200, saved.text)
            screen = saved.json()
            self.assertEqual(screen["settings"]["checkin_minutes"], minutes)

    def test_photo_keeps_a_large_original_and_renders_per_screen(self):
        screen = self.add_large_screen()
        photo = self.client.post(
            "/api/designs", data={"name": "Beach"}, files={"file": ("b.jpg", _photo(), "image/jpeg")}
        )
        self.assertEqual(photo.status_code, 201, photo.text)
        item = photo.json()
        original = Image.open(io.BytesIO(self.client.get(f"/api/designs/{item['id']}/original").content))
        # Kept whole (not cropped to 4:3), so a portrait screen can take its own crop.
        self.assertEqual(original.size, (2400, 1800))
        self.assertEqual(len(self.client.get(f"/api/designs/{item['id']}/frame").content), 30000)

        r = self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": item["id"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(self.client.get(f"/api/devices/{screen['id']}/frame").content), 960000)
        preview = Image.open(io.BytesIO(self.client.get(f"/api/devices/{screen['id']}/preview").content))
        self.assertEqual(preview.size, (1600, 1200))
        # A PicPak beside it still gets its own 30,000 bytes.
        picpak = self.client.get("/api/devices").json()[0]
        self.client.post(f"/api/devices/{picpak['id']}/show", json={"item_id": item["id"]})
        self.assertEqual(len(self.client.get(f"/api/devices/{picpak['id']}/frame").content), 30000)

    def test_small_photo_is_not_enlarged(self):
        photo = self.client.post(
            "/api/designs",
            data={"name": "Small"},
            files={"file": ("s.jpg", _photo((640, 480)), "image/jpeg")},
        )
        original = Image.open(
            io.BytesIO(self.client.get(f"/api/designs/{photo.json()['id']}/original").content)
        )
        self.assertEqual(original.size, (640, 480))

    def test_portrait_screen_gets_an_upright_layout(self):
        screen = self.add_large_screen()
        item = next(d for d in self.client.get("/api/designs").json() if d.get("template") == "text")
        self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": item["id"]})
        landscape = self.client.get(f"/api/devices/{screen['id']}/frame").content
        turned = {**screen["settings"], "orientation": "portrait"}
        r = self.client.put(f"/api/devices/{screen['id']}/settings", json=turned)
        self.assertEqual(r.status_code, 200, r.text)
        # Shown again for the new shape: the same panel bytes, a different picture, an upright preview.
        portrait = self.client.get(f"/api/devices/{screen['id']}/frame").content
        self.assertEqual(len(portrait), 960000)
        self.assertNotEqual(portrait, landscape)
        preview = Image.open(io.BytesIO(self.client.get(f"/api/devices/{screen['id']}/preview").content))
        self.assertEqual(preview.size, (1200, 1600))
        bad = {**r.json()["settings"], "orientation": "sideways"}
        self.assertEqual(self.client.put(f"/api/devices/{screen['id']}/settings", json=bad).status_code, 422)

    def test_portrait_picpak_and_new_portrait_screen(self):
        picpak = self.client.get("/api/devices").json()[0]
        self.assertEqual(picpak["settings"]["orientation"], "landscape")
        r = self.client.post(
            "/api/devices", json={"kind": "simulator", "name": "Hall", "orientation": "portrait"}
        )
        self.assertEqual(r.status_code, 201, r.text)
        screen = r.json()
        self.assertEqual(screen["settings"]["orientation"], "portrait")
        item = next(d for d in self.client.get("/api/designs").json() if d.get("template") == "text")
        self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": item["id"]})
        self.assertEqual(len(self.client.get(f"/api/devices/{screen['id']}/frame").content), 30000)
        preview = Image.open(io.BytesIO(self.client.get(f"/api/devices/{screen['id']}/preview").content))
        self.assertEqual(preview.size, (300, 400))

    def test_render_follows_item_changes(self):
        screen = self.add_large_screen()
        item = next(d for d in self.client.get("/api/designs").json() if d.get("template") == "text")
        self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": item["id"]})
        before = self.client.get(f"/api/devices/{screen['id']}/frame").content
        changed = {**(item.get("config") or {}), "text": "Something else entirely"}
        r = self.client.put(f"/api/designs/{item['id']}", json={"config": changed})
        self.assertEqual(r.status_code, 200, r.text)
        after = self.client.get(f"/api/devices/{screen['id']}/frame").content
        self.assertEqual(len(after), 960000)
        self.assertNotEqual(before, after)


if __name__ == "__main__":
    unittest.main()
