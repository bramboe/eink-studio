"""Photo style: classic matches the PicPak app; better dithers against the panel's measured colours."""

from __future__ import annotations

import sys
import tempfile
import time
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
    photo_style,
    quantize_dither,
    render_rgb,
    set_photo_style,
)
from eink_studio.render.photo import (  # noqa: E402
    _RGB_TO_XYZ as RGB_TO_XYZ,
    INK_LAB,
    fit_to_panel,
    ink_rules,
    lab_to_linear,
    quantize_photo,
    srgb_to_lab,
)


def _flat(colour) -> bytes:
    return Image.new("RGB", (WIDTH, HEIGHT), colour).tobytes()


def _gradient() -> bytes:
    return Image.linear_gradient("L").convert("RGB").resize((WIDTH, HEIGHT)).tobytes()


class RenderTests(unittest.TestCase):
    def tearDown(self):
        set_photo_style("classic")

    def test_classic_is_the_default_and_unchanged(self):
        self.assertEqual(photo_style(), "classic")
        rgb = _gradient()
        self.assertEqual(render_rgb(rgb).codes, quantize_dither(rgb))

    def test_better_follows_the_app_style(self):
        rgb = _gradient()
        set_photo_style("better")
        self.assertEqual(render_rgb(rgb).codes, quantize_photo(rgb))
        self.assertEqual(len(render_rgb(rgb).frame), WIDTH * HEIGHT // 4)
        with self.assertRaises(ValueError):
            set_photo_style("sparkly")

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
        set_photo_style("classic")

    def _wait(self):
        for _ in range(100):
            if not self.client.get("/api/settings/photos").json()["updating"]:
                return
            time.sleep(0.05)
        self.fail("library was not rendered again")

    def test_switching_renders_the_library_again_and_is_saved(self):
        image = BytesIO()
        Image.linear_gradient("L").convert("RGB").resize((800, 600)).save(image, format="PNG")
        item = self.client.post(
            "/api/designs",
            data={"name": "Gradient"},
            files={"file": ("g.png", image.getvalue(), "image/png")},
        ).json()
        folder = self.settings.data_dir / "designs" / item["id"]
        before = (folder / "frame.bin").read_bytes()
        self.assertEqual(self.client.get("/api/settings/photos").json()["style"], "classic")

        changed = self.client.put("/api/settings/photos", json={"style": "better"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self._wait()
        after = (folder / "frame.bin").read_bytes()
        self.assertNotEqual(before, after)
        listed = next(d for d in self.client.get("/api/designs").json() if d["id"] == item["id"])
        self.assertEqual(listed["updated_at"], item["updated_at"])
        self.assertIn("rendered_at", listed)

        # Saved: a new start of the app keeps the style.
        set_photo_style("classic")
        with TestClient(create_app(self.settings)) as again:
            self.assertEqual(again.get("/api/settings/photos").json()["style"], "better")

        self.client.put("/api/settings/photos", json={"style": "classic"})
        self._wait()
        self.assertEqual((folder / "frame.bin").read_bytes(), before)

    def test_rejects_unknown_style(self):
        self.assertEqual(self.client.put("/api/settings/photos", json={"style": "x"}).status_code, 422)

    def test_before_and_after_show_a_sample_then_your_newest_photo(self):
        def picture(style):
            response = self.client.get(f"/api/settings/photos/compare/{style}")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["content-type"], "image/png")
            image = Image.open(BytesIO(response.content))
            self.assertEqual(image.size, (WIDTH, HEIGHT))
            return response.content

        sample = picture("classic"), picture("better")
        self.assertNotEqual(*sample)
        self.assertEqual(self.client.get("/api/settings/photos/compare/sparkly").status_code, 404)

        image = BytesIO()
        Image.new("RGB", (800, 600), (200, 120, 60)).save(image, format="PNG")
        self.client.post(
            "/api/designs", data={"name": "Orange"}, files={"file": ("o.png", image.getvalue(), "image/png")}
        )
        self.assertNotEqual(picture("better"), sample[1])
        self.assertEqual(
            self.client.get("/api/settings/photos").json()["style"], "classic"
        )  # looking changes nothing


if __name__ == "__main__":
    unittest.main()
