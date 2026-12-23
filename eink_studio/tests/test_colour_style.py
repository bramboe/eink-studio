"""Colour style, per item: classic matches the PicPak app; better works with the panel's measured colours."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.render import (  # noqa: E402
    HEIGHT,
    PALETTE,
    WIDTH,
    item_colour_style,
    quantize_dither,
    quantize_flat,
    render_flat,
    render_rgb,
)
from eink_studio.render.photo import (  # noqa: E402
    _RGB_TO_XYZ as RGB_TO_XYZ,
    INK_LAB,
    fit_to_panel,
    ink_rules,
    lab_to_linear,
    quantize_flat_inks,
    quantize_photo,
    srgb_to_lab,
)


def _flat(colour) -> bytes:
    return Image.new("RGB", (WIDTH, HEIGHT), colour).tobytes()


def _gradient() -> bytes:
    return Image.linear_gradient("L").convert("RGB").resize((WIDTH, HEIGHT)).tobytes()


class RenderTests(unittest.TestCase):
    def test_classic_is_the_default_and_unchanged(self):
        rgb = _gradient()
        self.assertEqual(render_rgb(rgb).codes, quantize_dither(rgb))
        self.assertEqual(render_flat(rgb).codes, quantize_flat(rgb))
        self.assertEqual(item_colour_style({}), "classic")
        self.assertEqual(item_colour_style({"colour_style": "sparkly"}), "classic")

    def test_better_on_request(self):
        rgb = _gradient()
        self.assertEqual(render_rgb(rgb, "better").codes, quantize_photo(rgb))
        self.assertEqual(render_flat(rgb, "better").codes, quantize_flat_inks(rgb))
        self.assertEqual(len(render_rgb(rgb, "better").frame), WIDTH * HEIGHT // 4)

    def test_text_stays_crisp_and_inks_stay_themselves(self):
        """Flat colours get one ink each, no dots; the four logical inks map to themselves."""
        for code, colour in enumerate(PALETTE):
            self.assertEqual(set(quantize_flat_inks(_flat(colour))), {code}, colour)
        self.assertEqual(len(set(quantize_flat_inks(_flat((150, 150, 150))))), 1)

    def test_in_between_colours_pick_the_ink_that_looks_nearest(self):
        """In pure RGB a dark red is nearest black and a pink nearest white; on a real panel, whose red ink is
        dark and whose white is grey, both are nearest red."""
        for colour in ((120, 20, 20), (240, 150, 160)):
            self.assertNotEqual(set(quantize_flat(_flat(colour))), {3}, colour)
            self.assertEqual(set(quantize_flat_inks(_flat(colour))), {3}, colour)

    def test_exact_inks_stay_one_clean_colour(self):
        for code, colour in enumerate(PALETTE):
            self.assertEqual(set(quantize_photo(_flat(colour))), {code}, colour)

    def test_near_grey_gets_no_colour_dots(self):
        codes = quantize_photo(_flat((128, 126, 124)))
        self.assertEqual(set(codes), {0, 1})
        # Dots mix in light, not in lightness: the share of white dots is what gives the target's light.
        target = fit_to_panel(srgb_to_lab(np.array([[128, 126, 124]])))[0]
        y = [lab_to_linear(c) @ RGB_TO_XYZ[1] for c in (target, INK_LAB[0], INK_LAB[1])]
        self.assertAlmostEqual(codes.count(1) / len(codes), (y[0] - y[1]) / (y[2] - y[1]), delta=0.05)

    def test_dark_brown_does_not_turn_red(self):
        codes = quantize_photo(_flat((70, 45, 30)))
        self.assertLess(codes.count(3) / len(codes), 0.25)

    def test_dots_spread_out_evenly(self):
        """Direct Binary Search leaves no clumps: a flat light grey has almost no 2 x 2 blocks of black dots."""
        codes = np.frombuffer(bytes(quantize_photo(_flat((200, 200, 200)))), np.uint8).reshape(HEIGHT, WIDTH)
        black = codes == 0
        clumps = black[:-1, :-1] & black[1:, :-1] & black[:-1, 1:] & black[1:, 1:]
        self.assertLess(clumps.mean(), 0.01)

    def test_golden_yellow_has_no_black_specks(self):
        """A golden yellow is mixed from yellow with red and white, not with black dots that read as dirt."""
        codes = quantize_photo(_flat((239, 192, 64)))
        self.assertLess(codes.count(0) / len(codes), 0.03)
        self.assertGreater(codes.count(2) / len(codes), 0.6)

    def test_a_smooth_red_to_yellow_gradient_has_no_seam(self):
        """Both colour inks may be used all along a red-to-yellow gradient, so no edge appears where one stops."""
        ramp = np.linspace((150, 40, 40), (240, 190, 60), WIDTH)
        pixels = np.broadcast_to(ramp, (HEIGHT, WIDTH, 3)).astype(np.uint8)
        _, allow = ink_rules(fit_to_panel(srgb_to_lab(pixels)))
        self.assertEqual(set(np.unique(allow).tolist()), {0b1111})

    def test_deep_shadows_and_bright_skies_stay_clean(self):
        self.assertEqual(set(quantize_photo(_flat((12, 12, 12)))), {0})
        self.assertEqual(set(quantize_photo(_flat((248, 248, 248)))), {1})

    def test_a_red_photo_is_mostly_red_ink(self):
        codes = quantize_photo(_flat((190, 40, 50)))
        self.assertGreater(codes.count(3) / len(codes), 0.6)

    def test_lightness_fits_between_the_inks(self):
        lab = fit_to_panel(srgb_to_lab(np.asarray(Image.linear_gradient("L").convert("RGB"))))
        self.assertGreaterEqual(lab[..., 0].min(), INK_LAB[0][0] - 1e-6)
        self.assertLessEqual(lab[..., 0].max(), INK_LAB[1][0] + 1e-6)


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

    def _photo(self, name="Gradient") -> dict:
        image = BytesIO()
        Image.linear_gradient("L").convert("RGB").resize((800, 600)).save(image, format="PNG")
        saved = self.client.post(
            "/api/designs", data={"name": name}, files={"file": ("g.png", image.getvalue(), "image/png")}
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        return saved.json()

    def _reminders(self) -> dict:
        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Shopping",
                "template_id": "reminders",
                "values": '{"list": "Shopping", "items": "Milk"}',
            },
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        return saved.json()

    def _frame(self, item) -> bytes:
        return (self.settings.data_dir / "designs" / item["id"] / "frame.bin").read_bytes()

    def test_each_item_has_its_own_style(self):
        self.client.put("/api/settings/colours", json={"style": "classic"})
        one, two = self._photo("One"), self._photo("Two")
        self.assertEqual(one["colour_style"], "classic")
        changed = self.client.put(f"/api/designs/{one['id']}", json={"colour_style": "better"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["colour_style"], "better")
        self.assertNotEqual(self._frame(one), self._frame(two))  # the other photo is untouched
        self.assertEqual(self.client.get(f"/api/designs/{two['id']}").json()["colour_style"], "classic")
        # Back to classic: the picture the PicPak app would send again.
        self.client.put(f"/api/designs/{one['id']}", json={"colour_style": "classic"})
        self.assertEqual(self._frame(one), self._frame(two))

    def test_other_panels_ignore_the_style(self):
        """Only PicPak inks are measured: a Spectra 6 screen renders an item the same in either style."""
        item = self._photo()
        spectra = self.client.get(f"/api/designs/{item['id']}/preview?panel=spectra6_133").content
        self.client.put(f"/api/designs/{item['id']}", json={"colour_style": "better"})
        self.assertEqual(
            self.client.get(f"/api/designs/{item['id']}/preview?panel=spectra6_133").content, spectra
        )

    def test_text_items_have_a_style_too(self):
        item = self._reminders()
        before = self._frame(item)
        changed = self.client.put(f"/api/designs/{item['id']}", json={"colour_style": "better"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["colour_style"], "better")
        self.assertEqual(len(self._frame(item)), len(before))

    def test_rejects_unknown_style(self):
        item = self._photo()
        self.assertEqual(
            self.client.put(f"/api/designs/{item['id']}", json={"colour_style": "x"}).status_code, 422
        )
        self.assertEqual(self.client.put("/api/settings/colours", json={"style": "x"}).status_code, 422)

    def test_new_items_start_in_the_chosen_style(self):
        self.assertEqual(self.client.get("/api/settings/colours").json()["style"], "measured")
        old = self._photo("Old")
        self.assertEqual(old["colour_style"], "measured")
        before = self._frame(old)
        self.assertEqual(self.client.put("/api/settings/colours", json={"style": "better"}).status_code, 200)
        self.assertEqual(self._frame(old), before)  # items you have keep their style
        new = self._photo("New")
        self.assertEqual(new["colour_style"], "better")
        self.assertNotEqual(self._frame(new), before)
        self.assertEqual(self._reminders()["colour_style"], "better")
        with TestClient(create_app(self.settings)) as again:  # saved
            self.assertEqual(again.get("/api/settings/colours").json()["style"], "better")

    def test_photos_keep_the_style_of_version_0_1_32(self):
        """0.1.32 had one style for the whole app: on the first start after, each photo gets it as its own."""
        item, notes = self._photo(), self._reminders()
        for folder in (item, notes):
            path = self.settings.data_dir / "designs" / folder["id"] / "design.json"
            data = json.loads(path.read_text())
            data.pop("colour_style")
            path.write_text(json.dumps(data))
        (self.settings.data_dir / "photos.json").write_text('{"style": "better"}')
        with TestClient(create_app(self.settings)) as again:
            self.assertEqual(again.get(f"/api/designs/{item['id']}").json()["colour_style"], "better")
            self.assertNotIn(
                "colour_style", again.get(f"/api/designs/{notes['id']}").json()
            )  # was always classic

    def test_before_and_after_of_one_item(self):
        item = self._photo()
        classic = self.client.get(f"/api/settings/colours/compare/classic?item={item['id']}")
        better = self.client.get(f"/api/settings/colours/compare/better?item={item['id']}")
        self.assertEqual((classic.status_code, better.status_code), (200, 200))
        self.assertNotEqual(classic.content, better.content)
        self.assertEqual(self.client.get("/api/settings/colours/compare/better?item=nope").status_code, 404)

    def test_before_and_after_show_a_sample_then_your_newest_photo(self):
        def picture(style):
            response = self.client.get(f"/api/settings/colours/compare/{style}")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["content-type"], "image/png")
            image = Image.open(BytesIO(response.content))
            self.assertEqual(image.size, (WIDTH, HEIGHT))
            return response.content

        sample = picture("classic"), picture("better")
        self.assertNotEqual(*sample)
        self.assertEqual(self.client.get("/api/settings/colours/compare/sparkly").status_code, 404)

        image = BytesIO()
        Image.new("RGB", (800, 600), (200, 120, 60)).save(image, format="PNG")
        self.client.post(
            "/api/designs", data={"name": "Orange"}, files={"file": ("o.png", image.getvalue(), "image/png")}
        )
        self.assertNotEqual(picture("better"), sample[1])
        self.assertEqual(
            self.client.get("/api/settings/colours").json()["style"], "measured"
        )  # looking changes nothing


if __name__ == "__main__":
    unittest.main()
