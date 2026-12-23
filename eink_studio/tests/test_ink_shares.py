"""The "measured" colour style: a colour becomes shares of the panel's measured inks, and those are dithered."""

from __future__ import annotations

import io
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.panels import PANELS, render_for  # noqa: E402
from eink_studio.render import FRAME_BYTES, PALETTE, PANEL_COLORS, unpack  # noqa: E402
from eink_studio.render.inks import (  # noqa: E402
    PHOTO_LIFT,
    InkMixer,
    fit_to_inks,
    ink_light,
    mixer_for,
    oklab,
    quantize_graphic_inks,
    quantize_photo_inks,
    scale_photo,
    spread_shares,
)

PICPAK = PANELS["picpak_42"]
ORANGE = (208, 63, 24)


# ---------- the reference: make_image.py of the PicPak demo, standard library only, kept as it was ----------
def _ref_lin(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _ref_oklab(c):
    r, g, b = (max(0.0, x) for x in c)
    l_ = (0.41222 * r + 0.53633 * g + 0.05145 * b) ** (1 / 3)
    m = (0.21190 * r + 0.68070 * g + 0.10740 * b) ** (1 / 3)
    s = (0.08830 * r + 0.28172 * g + 0.62998 * b) ** (1 / 3)
    return (
        0.21045 * l_ + 0.79362 * m - 0.00407 * s,
        1.97800 * l_ - 2.42859 * m + 0.45059 * s,
        0.02590 * l_ + 0.78277 * m - 0.80868 * s,
    )


def _ref_ink_mix(real, lab_target):
    n, grid = 12, []
    for a in range(n + 1):
        for b in range(n + 1 - a):
            for c in range(n + 1 - a - b):
                w = (a / n, b / n, c / n, (n - a - b - c) / n)
                grid.append((w, _ref_oklab([sum(w[k] * real[k][i] for k in range(4)) for i in range(3)])))
    t = [round(v * 150) / 150 for v in lab_target]
    chroma = math.hypot(t[1], t[2])

    def cost(q):
        dc = math.hypot(q[1], q[2]) - chroma
        dh = max(0, (q[1] - t[1]) ** 2 + (q[2] - t[2]) ** 2 - dc * dc)
        return 0.6 * (q[0] - t[0]) ** 2 + 0.35 * dc * dc + 2.5 * dh

    w, q = min(grid, key=lambda g: cost(g[1]))
    best, step = cost(q), 1 / 24
    while step > 1 / 400:
        better = False
        for i in range(4):
            for j in range(4):
                if i != j and w[i] >= step:
                    v = list(w)
                    v[i] -= step
                    v[j] += step
                    e = cost(_ref_oklab([sum(v[k] * real[k][c] for k in range(4)) for c in range(3)]))
                    if e < best - 1e-9:
                        best, w, better = e, v, True
        if not better:
            step /= 2
    return w


def _ref_dither(px):
    px = [[list(p) for p in row] for row in px]
    height, width, out = len(px), len(px[0]), []
    for y in range(height):
        row, ltr = [0] * width, y % 2 == 0
        for x in range(width) if ltr else range(width - 1, -1, -1):
            p = px[y][x]
            i = min(range(4), key=lambda k: -p[k])
            row[x] = i
            for dx, dy, w in ((1, 0, 7), (-1, 1, 3), (0, 1, 5), (1, 1, 1)):
                nx = x + (dx if ltr else -dx)
                if 0 <= nx < width and y + dy < height:
                    q = px[y + dy][nx]
                    for c in range(4):
                        q[c] = min(1.4, max(-0.4, q[c] + (p[c] - float(i == c)) * w / 16))
        out.append(row)
    return out


# ---------- helpers ----------
def _flat(colour) -> bytes:
    return bytes(colour) * (400 * 300)


def _colourful(width=400, height=300) -> Image.Image:
    seed = np.random.default_rng(3).integers(0, 255, (6, 8, 3), np.uint8)
    return Image.fromarray(seed).resize((width, height), Image.Resampling.BICUBIC)


def _share(codes) -> np.ndarray:
    return np.bincount(np.frombuffer(bytes(codes), np.uint8), minlength=4) / len(codes)


def _hue(lab) -> float:
    return math.degrees(math.atan2(lab[2], lab[1]))


class ReferenceTests(unittest.TestCase):
    def test_same_ink_mix_as_the_reference(self):
        real = [tuple(_ref_lin(v / 255) for v in c) for c in PANEL_COLORS]
        colours = np.vstack(
            (np.random.default_rng(1).integers(0, 256, (24, 3)), [ORANGE, (70, 45, 30), (239, 192, 64)])
        ).astype(np.uint8)
        lab = oklab(fit_to_inks(colours, PANEL_COLORS, PHOTO_LIFT))
        mine = InkMixer(PANEL_COLORS).shares(lab)
        for colour, target, shares in zip(colours.tolist(), lab.tolist(), mine):
            np.testing.assert_allclose(shares, _ref_ink_mix(real, target), atol=1e-6, err_msg=str(colour))

    def test_same_dots_as_the_reference(self):
        pixels = np.asarray(_colourful(80, 60))
        shares = mixer_for(PANEL_COLORS).shares(oklab(fit_to_inks(pixels, PANEL_COLORS, PHOTO_LIFT)))
        mine = np.frombuffer(bytes(spread_shares(shares)), np.uint8).reshape(60, 80)
        self.assertGreater((mine == np.array(_ref_dither(shares.tolist()))).mean(), 0.995)


class ColourTests(unittest.TestCase):
    def test_a_grey_ramp_is_black_and_white(self):
        ramp = np.repeat(np.linspace(0, 255, 400).round().astype(np.uint8)[None, :, None], 300, 0)
        share = _share(quantize_photo_inks(np.repeat(ramp, 3, -1).tobytes()))
        self.assertLess(share[2] + share[3], 0.001)
        self.assertGreater(share[:2].min(), 0.2)

    def test_almost_grey_stays_almost_free_of_colour(self):
        share = _share(quantize_photo_inks(_flat((128, 127, 126))))
        self.assertLess(share[2] + share[3], 0.05)

    def test_orange_is_red_with_some_yellow_and_keeps_its_hue(self):
        share = _share(quantize_photo_inks(_flat(ORANGE)))
        self.assertGreater(share[3], 0.5)
        self.assertGreater(share[2], 0.02)
        self.assertGreater(share[3], share[2])
        shown = oklab(share @ ink_light(PANEL_COLORS))
        asked = oklab(ink_light([ORANGE]))[0]
        self.assertLessEqual(abs((_hue(shown) - _hue(asked) + 180) % 360 - 180), 5)

    def test_exact_inks_stay_one_clean_colour(self):
        for code, colour in enumerate(PALETTE):
            self.assertEqual(set(quantize_photo_inks(_flat(colour))), {code}, colour)
            self.assertEqual(set(quantize_graphic_inks(_flat(colour))), {code}, colour)

    def test_text_and_graphics_have_no_dots_and_greys_stay_grey(self):
        wanted = {
            (100, 100, 100): 0,
            (150, 150, 150): 1,
            (200, 200, 200): 1,
            (120, 20, 20): 3,
            (255, 200, 40): 2,
        }
        for colour, code in wanted.items():
            self.assertEqual(set(quantize_graphic_inks(_flat(colour))), {code}, colour)

    def test_mixes_are_remembered(self):
        mixer = InkMixer(PANEL_COLORS)
        lab = oklab(fit_to_inks(np.asarray(_colourful()), PANEL_COLORS))
        first = mixer.shares(lab)
        mixer._solve = lambda target: self.fail("worked out again")
        np.testing.assert_array_equal(mixer.shares(lab), first)

    def test_another_set_of_inks_works_too(self):
        """The palette is a setting of the panel: six inks give six codes, without other code."""
        six = (*PANEL_COLORS, (40, 82, 170), (40, 110, 60))
        logical = (*PALETTE, (0, 0, 255), (0, 255, 0))
        blue = quantize_photo_inks(bytes((40, 80, 200)) * 1200, 40, 30, six, logical)
        self.assertGreater(blue.count(4) / len(blue), 0.5)


class ScaleTests(unittest.TestCase):
    def test_shrinking_averages_light_not_numbers(self):
        """Fine black and white lines reflect half the light: sRGB 188, not 128."""
        lines = np.zeros((600, 800, 3), np.uint8)
        lines[::2] = 255
        small = np.asarray(scale_photo(Image.fromarray(lines), (400, 300)))
        self.assertAlmostEqual(float(small.mean()), 188, delta=1)

    def test_every_size_comes_out_right(self):
        for source in ((1200, 900), (400, 300), (100, 75)):
            self.assertEqual(scale_photo(_colourful(*source), (400, 300)).size, (400, 300))


class FrameTests(unittest.TestCase):
    def _shown(self, frame: bytes) -> np.ndarray:
        inks = np.array(PICPAK["palette"]["inks"], np.uint8)
        return inks[np.frombuffer(bytes(unpack(frame)), np.uint8)].reshape(300, 400, 3)

    def test_the_frame_unpacks_to_exactly_the_preview(self):
        for portrait, size in ((False, (400, 300)), (True, (300, 400))):
            result = render_for(PICPAK, _colourful(*size), True, portrait, "measured")
            self.assertEqual(len(result.frame), FRAME_BYTES)
            self.assertEqual(FRAME_BYTES, 30000)
            preview = Image.open(io.BytesIO(result.preview)).convert("RGB")
            self.assertEqual(preview.size, size)
            native = preview.rotate(90, expand=True) if portrait else preview
            np.testing.assert_array_equal(np.asarray(native), self._shown(result.frame))

    def test_rows_are_turned_once(self):
        """The panel reads its bottom row first: a red top row ends up in the last 100 bytes."""
        picture = Image.new("RGB", (400, 300), (255, 255, 255))
        picture.paste((255, 0, 0), (0, 0, 400, 1))
        frame = render_for(PICPAK, picture, True, False, "measured").frame
        self.assertEqual(frame[-100:], b"\xff" * 100)
        self.assertEqual(frame[:100], b"\x55" * 100)


class AppTests(unittest.TestCase):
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

    def _photo(self) -> dict:
        data = io.BytesIO()
        _colourful(800, 600).save(data, format="PNG")
        saved = self.client.post(
            "/api/designs", data={"name": "P"}, files={"file": ("p.png", data.getvalue(), "image/png")}
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        return saved.json()

    def test_a_new_photo_and_a_saved_one_are_the_same_picture(self):
        item = self._photo()
        self.assertEqual(item["colour_style"], "measured")
        path = self.settings.data_dir / "designs" / item["id"] / "frame.bin"
        first = path.read_bytes()
        self.client.put(f"/api/designs/{item['id']}", json={"name": "Again"})
        self.assertEqual(path.read_bytes(), first)

    def test_compare_shows_what_the_screen_gets(self):
        item = self._photo()
        for shape, size in (("landscape", (400, 300)), ("portrait", (300, 400))):
            url = f"/api/settings/colours/compare/%s?item={item['id']}&shape={shape}"
            corrected, without = (self.client.get(url % style).content for style in ("measured", "classic"))
            self.assertNotEqual(corrected, without)
            self.assertEqual(Image.open(io.BytesIO(corrected)).size, size)
            preview = self.client.get(f"/api/designs/{item['id']}/preview?shape={shape}").content
            np.testing.assert_array_equal(
                np.asarray(Image.open(io.BytesIO(corrected)).convert("RGB")),
                np.asarray(Image.open(io.BytesIO(preview)).convert("RGB")),
            )
        self.assertEqual(self.client.get(url % "measured" + "x").status_code, 422)

    def test_an_older_setting_moves_on_once_and_a_choice_stays(self):
        (self.settings.data_dir / "photos.json").write_text('{"style": "better", "per_item": true}')
        read = lambda: self.client.get("/api/settings/colours").json()["style"]  # noqa: E731
        self.assertEqual(read(), "measured")
        self.client.put("/api/settings/colours", json={"style": "better"})
        self.assertEqual(read(), "better")

    def test_the_profile_names_the_inks_and_their_source(self):
        panels = {panel["id"]: panel for panel in self.client.get("/api/info").json()["panels"]}
        self.assertEqual(panels["picpak_42"]["palette"]["inks"], [list(c) for c in PANEL_COLORS])
        self.assertIn("open-PicPak", panels["picpak_42"]["palette"]["source"])
        self.assertIsNone(panels["spectra6_133"]["palette"])


if __name__ == "__main__":
    unittest.main()
