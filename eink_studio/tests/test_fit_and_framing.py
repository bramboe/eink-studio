"""Content made by the app fits every screen and orientation; photos can be framed per orientation."""

from __future__ import annotations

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
from eink_studio.panels import clean_crop, clean_mat, crop_box, mat_window  # noqa: E402
from eink_studio.render.templates import TEMPLATE_SPECS, create_template  # noqa: E402

RED, YELLOW = (220, 30, 30), (240, 210, 20)


def _photo() -> bytes:
    """2400×1600: red on the left third, yellow on the right third, blue in between."""
    image = Image.new("RGB", (2400, 1600), (40, 80, 200))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 799, 1599), fill=RED)
    draw.rectangle((1600, 0, 2399, 1599), fill=YELLOW)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def _is(pixel, colour) -> bool:
    return sum(abs(a - b) for a, b in zip(pixel[:3], colour, strict=False)) < 150


class CropTests(unittest.TestCase):
    def test_clean_crop(self):
        self.assertEqual(clean_crop(None), {})
        self.assertEqual(clean_crop({"portrait": {"cx": 0.2, "cy": 0.5, "zoom": 2}})["portrait"]["zoom"], 2)
        self.assertEqual(clean_crop({"portrait": None}), {})
        self.assertEqual(
            clean_crop({"landscape-2": {"cx": 0.2}})["landscape-2"], {"cx": 0.2, "cy": 0.5, "zoom": 1}
        )
        for bad in (
            {"square": {}},
            {"landscape-1": {}},
            {"landscape-5": {}},
            {"portrait": {"cx": 2}},
            {"portrait": {"zoom": 9}},
            {"portrait": {"x": 1}},
            [],
        ):
            with self.assertRaises(ValueError):
                clean_crop(bad)

    def test_crop_box_stays_inside(self):
        self.assertEqual(crop_box((2400, 1600), 3 / 4, None), (600, 0, 1800, 1600))
        self.assertEqual(crop_box((2400, 1600), 3 / 4, {"cx": 0, "cy": 0.5, "zoom": 1}), (0, 0, 1200, 1600))
        left, top, right, bottom = crop_box((2400, 1600), 4 / 3, {"cx": 1, "cy": 1, "zoom": 2})
        self.assertEqual((right, bottom), (2400, 1600))
        self.assertAlmostEqual((right - left) / (bottom - top), 4 / 3, places=2)


class MatTests(unittest.TestCase):
    def test_clean_mat(self):
        self.assertIsNone(clean_mat(None))
        self.assertEqual(clean_mat({}), {"colour": "white", "line": True, "size": {}, "ratio": {}})
        merged = clean_mat(
            {"size": {"portrait": 0.6}, "ratio": {"portrait": "4:5"}, "line": False},
            {"colour": "black", "size": {"landscape": 0.9}},
        )
        self.assertEqual(
            merged,
            {
                "colour": "black",
                "line": False,
                "size": {"landscape": 0.9, "portrait": 0.6},
                "ratio": {"portrait": "4:5"},
            },
        )
        for bad in (
            {"colour": "pink"},
            {"size": {"portrait": 0.2}},
            {"size": {"square": 0.5}},
            {"width": 1},
            {"ratio": {"portrait": "7:3"}},
            {"line": "yes"},
        ):
            with self.assertRaises(ValueError):
                clean_mat(bad)

    def test_window_keeps_the_photo_shape_with_a_wider_bottom(self):
        left, top, right, bottom = mat_window((300, 400), 3 / 2, 0.8)
        self.assertAlmostEqual((right - left) / (bottom - top), 3 / 2, places=1)
        self.assertEqual(left, 300 - right)
        self.assertLess(top, 400 - bottom)


class TemplateFitTests(unittest.TestCase):
    def test_every_template_fits_both_orientations(self):
        long = "A very long piece of text that would never fit on one line of a small screen at all"
        values = {"title": long, "message": long, "text": long, "name": long, "date": long, "location": long}
        photo = Image.new("RGB", (400, 300), (120, 120, 120))
        for spec in TEMPLATE_SPECS:
            if spec["id"] in ("drawing", "combo"):  # a combination needs two items: test_weather_combo.py
                continue
            for portrait in (False, True):
                for resolution in (1, 4):
                    with self.subTest(template=spec["id"], portrait=portrait, resolution=resolution):
                        image = create_template(
                            spec["id"], dict(values), photo, resolution=resolution, portrait=portrait
                        )
                        expected = (300, 400) if portrait else (400, 300)
                        self.assertEqual(image.size, tuple(v * resolution for v in expected))


def _circle() -> bytes:
    """2400×1600, white with a black circle of 600 across in the middle."""
    image = Image.new("RGB", (2400, 1600), "white")
    ImageDraw.Draw(image).ellipse((900, 500, 1500, 1100), fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _dark(image: Image.Image) -> tuple[int, int, int, int]:
    return image.convert("L").point(lambda value: 255 if value < 90 else 0).getbbox()


class SplitTests(unittest.TestCase):
    """A photo over screens side by side is cut to their shape together, never stretched."""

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

    def add(self, data: bytes, **values) -> str:
        r = self.client.post(
            "/api/designs", data={"name": "Photo", **values}, files={"file": ("p.png", data, "image/png")}
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def picture(self, path: str) -> Image.Image:
        r = self.client.get(path)
        self.assertEqual(r.status_code, 200, r.text)
        return Image.open(io.BytesIO(r.content)).convert("RGB")

    def split(self, item: str, count: int = 2) -> list[dict]:
        screens = [d["id"] for d in self.client.get("/api/devices").json()[:count]]
        assignment = {"type": "item", "item_id": item, "slice": {"count": count}}
        r = self.client.post("/api/devices/assign", json={"device_ids": screens, "assignment": assignment})
        self.assertEqual(r.status_code, 200, r.text)
        return screens

    def on_screens(self, screens: list[str]) -> Image.Image:
        parts = [self.picture(f"/api/devices/{id_}/preview") for id_ in screens]
        together = Image.new("RGB", (sum(p.width for p in parts), parts[0].height))
        for index, part in enumerate(parts):
            together.paste(part, (index * part.width, 0))
        return together

    def test_a_circle_stays_a_circle(self):
        item = self.add(_circle())
        for style in ("classic", "measured", "better"):
            self.client.put(f"/api/designs/{item}", json={"colour_style": style})
            for shape, size in (("landscape", (800, 300)), ("portrait", (600, 400))):
                with self.subTest(style=style, shape=shape):
                    together = self.picture(f"/api/designs/{item}/preview?shape={shape}-2")
                    self.assertEqual(together.size, size)
                    left, top, right, bottom = _dark(together)
                    self.assertAlmostEqual(right - left, bottom - top, delta=5)
                    self.assertAlmostEqual((left + right) / 2, size[0] / 2, delta=3)

    def test_the_screens_get_what_the_preview_shows(self):
        item = self.add(_circle())
        screens = self.split(item)
        together = self.picture(f"/api/designs/{item}/preview?shape=landscape-2")
        self.assertEqual(self.on_screens(screens).tobytes(), together.tobytes())
        for index, id_ in enumerate(screens):
            part = self.picture(f"/api/designs/{item}/preview-slice?index={index}&count=2")
            self.assertEqual(self.picture(f"/api/devices/{id_}/preview").tobytes(), part.tobytes())

    def test_another_crop_reaches_the_screens_and_leaves_the_others_alone(self):
        item = self.add(_circle())
        screens = self.split(item)
        alone = self.picture(f"/api/designs/{item}/preview").tobytes()
        crop = {"landscape-2": {"cx": 0.5, "cy": 0.5, "zoom": 2}}
        r = self.client.put(f"/api/designs/{item}", json={"crop": crop})
        self.assertEqual(r.json()["crop"], {"landscape-2": {"cx": 0.5, "cy": 0.5, "zoom": 2.0}})
        self.assertEqual(self.picture(f"/api/designs/{item}/preview").tobytes(), alone)
        left, _, right, _ = _dark(self.on_screens(screens))
        self.assertAlmostEqual(right - left, 400, delta=6)  # twice as close
        self.client.put(
            f"/api/designs/{item}", json={"crop": {"landscape-2": {"cx": 0, "cy": 0.5, "zoom": 2}}}
        )
        self.assertGreater(_dark(self.on_screens(screens))[0], 500)  # moved to the right-hand screen
        self.client.put(f"/api/designs/{item}", json={"crop": {"landscape-2": None}})
        left, _, right, _ = _dark(self.on_screens(screens))
        self.assertAlmostEqual((left + right) / 2, 400, delta=3)

    def test_a_mat_goes_around_the_whole_picture(self):
        item = self.add(_circle())
        self.client.put(f"/api/designs/{item}", json={"mat": {"colour": "red", "line": False}})
        together = self.picture(f"/api/designs/{item}/preview?shape=landscape-2")
        self.assertEqual(together.getpixel((5, 150)), together.getpixel((795, 150)))
        self.assertNotEqual(together.getpixel((5, 150)), together.getpixel((410, 40)))
        left, top, right, bottom = _dark(together.crop((250, 20, 550, 260)))
        self.assertAlmostEqual(right - left, bottom - top, delta=5)

    def test_a_clock_stays_on_the_picture(self):
        r = self.client.post(
            "/api/designs/template",
            data={"name": "Clock", "template_id": "photo_clock", "values": '{"time": "12:34"}'},
            files={"file": ("p.png", _circle(), "image/png")},
        )
        self.assertLess(r.status_code, 300, r.text)
        together = self.picture(f"/api/designs/{r.json()['id']}/preview?shape=landscape-2")
        self.assertEqual(together.size, (800, 300))
        for x in (300, 780):
            self.assertLess(sum(together.getpixel((x, 295))), 120)  # its bar runs below both screens

    def test_only_two_to_four_screens(self):
        item = self.add(_circle())
        for query in (
            "preview?shape=landscape-5",
            "preview-slice?index=2&count=2",
            "preview-slice?index=0&count=5",
        ):
            self.assertEqual(self.client.get(f"/api/designs/{item}/{query}").status_code, 422, query)
        slice_ = f"/api/designs/{item}/preview-slice?index=0&count=2"
        self.assertEqual(self.client.get(slice_ + "&shape=square").status_code, 422)
        self.assertEqual(self.client.get(slice_ + "&panel=none").status_code, 422)
        self.assertEqual(self.picture(slice_ + "&shape=portrait&panel=spectra6_133").size, (1200, 1600))


class FramingTests(unittest.TestCase):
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
        r = self.client.post(
            "/api/designs", data={"name": "Photo"}, files={"file": ("p.jpg", _photo(), "image/jpeg")}
        )
        self.assertEqual(r.status_code, 201, r.text)
        self.item = r.json()

    def tearDown(self):
        self.tempdir.cleanup()

    def preview(self, **params) -> Image.Image:
        r = self.client.get(f"/api/designs/{self.item['id']}/preview", params=params)
        self.assertEqual(r.status_code, 200, r.text)
        return Image.open(io.BytesIO(r.content)).convert("RGB")

    def frame(self, crop):
        r = self.client.put(f"/api/designs/{self.item['id']}", json={"name": "Photo", "crop": crop})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_preview_per_shape_and_panel(self):
        self.assertEqual(self.preview().size, (400, 300))
        self.assertEqual(self.preview(shape="portrait").size, (300, 400))
        self.assertEqual(self.preview(shape="portrait", panel="spectra6_133").size, (1200, 1600))
        self.assertEqual(
            self.client.get(f"/api/designs/{self.item['id']}/preview?shape=square").status_code, 422
        )

    def test_portrait_framing_moves_the_photo(self):
        centred = self.preview(shape="portrait")
        self.assertFalse(_is(centred.getpixel((150, 200)), RED))
        self.frame({"portrait": {"cx": 0, "cy": 0.5, "zoom": 1}})
        self.assertTrue(_is(self.preview(shape="portrait").getpixel((150, 200)), RED))
        # Landscape is framed on its own: still centred, red left and yellow right.
        landscape = self.preview()
        self.assertTrue(_is(landscape.getpixel((10, 150)), RED))
        self.assertTrue(_is(landscape.getpixel((390, 150)), YELLOW))
        # The original, cut for portrait, is the left of the photo.
        r = self.client.get(f"/api/designs/{self.item['id']}/original?shape=portrait")
        cut = Image.open(io.BytesIO(r.content)).convert("RGB")
        self.assertLess(cut.width, cut.height)
        self.assertTrue(_is(cut.getpixel((cut.width // 2, cut.height // 2)), RED))
        # Back to centred.
        self.frame({"portrait": None})
        self.assertFalse(_is(self.preview(shape="portrait").getpixel((150, 200)), RED))

    def test_a_portrait_screen_shows_the_framing(self):
        screen = self.client.post(
            "/api/devices",
            json={"kind": "simulator", "name": "S", "panel": "picpak_42", "orientation": "portrait"},
        ).json()
        self.frame({"portrait": {"cx": 1, "cy": 0.5, "zoom": 1}})
        self.client.post(f"/api/devices/{screen['id']}/show", json={"item_id": self.item["id"]})
        shown = Image.open(
            io.BytesIO(self.client.get(f"/api/devices/{screen['id']}/preview").content)
        ).convert("RGB")
        self.assertEqual(shown.size, (300, 400))
        self.assertTrue(_is(shown.getpixel((150, 200)), YELLOW))

    def test_original_of_a_template_is_laid_out_for_the_screen(self):
        r = self.client.post(
            "/api/designs/template", data={"name": "T", "template_id": "sensor", "values": "{}"}
        )
        self.assertEqual(r.status_code, 201, r.text)
        item = r.json()
        for params, size in (
            ({"shape": "portrait"}, (300, 400)),
            ({"shape": "portrait", "panel": "spectra6_133"}, (900, 1200)),
        ):
            got = self.client.get(f"/api/designs/{item['id']}/original", params=params)
            self.assertEqual(got.status_code, 200, got.text)
            self.assertEqual(Image.open(io.BytesIO(got.content)).size, size)

    def test_passe_partout(self):
        r = self.client.put(
            f"/api/designs/{self.item['id']}", json={"name": "Photo", "mat": {"colour": "white"}}
        )
        self.assertEqual(r.status_code, 200, r.text)
        portrait = self.preview(shape="portrait", panel="spectra6_133")
        # White mat around, the whole photo (red left, yellow right) in a landscape window.
        self.assertTrue(all(c > 200 for c in portrait.getpixel((600, 40))))
        self.assertTrue(all(c > 200 for c in portrait.getpixel((600, 1560))))
        top = next(y for y in range(1600) if not all(c > 200 for c in portrait.getpixel((600, y))))
        self.assertGreater(top, 300)
        self.assertTrue(_is(portrait.getpixel((150, 800)), RED))
        self.assertTrue(_is(portrait.getpixel((1050, 800)), YELLOW))
        # Smaller on portrait screens only.
        self.client.put(
            f"/api/designs/{self.item['id']}", json={"mat": {"size": {"portrait": 0.5}, "colour": "black"}}
        )
        smaller = self.preview(shape="portrait", panel="spectra6_133")
        self.assertLess(sum(smaller.getpixel((150, 800))), 120)
        item = next(d for d in self.client.get("/api/designs").json() if d["id"] == self.item["id"])
        self.assertEqual(
            item["mat"], {"colour": "black", "line": True, "size": {"portrait": 0.5}, "ratio": {}}
        )
        # A square red window on a PicPak, and blue (not on four-colour screens) turns black there.
        self.client.put(
            f"/api/designs/{self.item['id']}",
            json={"mat": {"colour": "red", "ratio": {"landscape": "1:1"}, "size": {"landscape": 0.9}}},
        )
        square = self.preview()
        row = [x for x in range(400) if not _is(square.getpixel((x, 140)), (164, 63, 55))]
        self.assertTrue(_is(square.getpixel((5, 5)), (164, 63, 55)))
        self.assertAlmostEqual(row[-1] - row[0], 0.9 * 300, delta=6)
        self.client.put(f"/api/designs/{self.item['id']}", json={"mat": {"colour": "blue"}})
        self.assertLess(sum(self.preview().getpixel((5, 5))), 120)
        self.assertEqual(self.preview(panel="spectra6_133").getpixel((5, 5))[2] > 120, True)
        # The original (before dithering) shows the passe-partout too.
        got = self.client.get(f"/api/designs/{self.item['id']}/original", params={"shape": "portrait"})
        original = Image.open(io.BytesIO(got.content)).convert("RGB")
        self.assertEqual(original.size, (900, 1200))
        self.assertLess(sum(original.getpixel((5, 5))), 60)  # blue mat is black on a PicPak
        # Off again: the photo fills the screen.
        self.client.put(f"/api/designs/{self.item['id']}", json={"mat": None})
        self.assertTrue(
            _is(self.preview(shape="portrait", panel="spectra6_133").getpixel((600, 40)), (40, 80, 200))
        )
        self.assertEqual(
            self.client.put(f"/api/designs/{self.item['id']}", json={"mat": {"colour": "pink"}}).status_code,
            422,
        )

    def test_bad_framing_is_refused(self):
        r = self.client.put(
            f"/api/designs/{self.item['id']}", json={"name": "Photo", "crop": {"portrait": {"zoom": 7}}}
        )
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
