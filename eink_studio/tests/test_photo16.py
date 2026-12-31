"""Photos in 16 shades: the image itself, making it in the background, and who gets it."""

import asyncio
import io
import json
import sys
import unittest
import zlib
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).resolve().parent)]
from eink_studio import panels, photo16  # noqa: E402
from eink_studio.devices import get_device, update_device  # noqa: E402
from eink_studio.frame_server import etag_of  # noqa: E402
from eink_studio.render import PALETTE, shades  # noqa: E402
from test_wifi_frames import Paired  # noqa: E402


def picture(size=(400, 300)) -> Image.Image:
    """Made up, with what the shades are for: greys, a dark red part with shading, brown and sky."""
    w, h = size
    y, x = np.mgrid[0:h, 0:w] / np.array([h, w]).reshape(2, 1, 1)
    grey = np.stack([255 * x] * 3, -1)
    red = np.stack([60 + 150 * x, 10 + 30 * x, 20 + 20 * x], -1)
    warm = np.stack([80 + 150 * x, 50 + 130 * x, 20 + 90 * x], -1)
    sky = np.stack([90 + 80 * x, 130 + 80 * x, 200 + 40 * x], -1)
    rows = np.select([y[..., None] < 0.25, y[..., None] < 0.5, y[..., None] < 0.75], [grey, red, warm], sky)
    return Image.fromarray(rows.astype(np.uint8))


def png(image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def lightness(dots, rows, columns) -> float:
    return float(shades.LAB[dots[rows, columns], 0].mean())


class LayoutTests(unittest.TestCase):
    """What firmware/picpak/main/photo16.c reads."""

    def setUp(self):
        self.dots = np.random.default_rng(3).integers(0, 16, (300, 400), dtype=np.uint8)
        self.data = shades.pack_shades(self.dots)

    def test_the_layout(self):
        self.assertEqual((len(self.data), self.data[:8]), (60012, b"PPC1S\0\0\0"))
        checked = zlib.crc32(self.data[:8] + self.data[12:])
        self.assertEqual(self.data[8:12], checked.to_bytes(4, "little"))
        # The bottom row comes first, its left dot in the high half of the first byte.
        self.assertEqual(self.data[12], self.dots[299, 0] << 4 | self.dots[299, 1])
        self.assertEqual(self.data[-1], self.dots[0, 398] << 4 | self.dots[0, 399])
        np.testing.assert_array_equal(shades.unpack_shades(self.data), self.dots)

    def test_upside_down(self):
        turned = shades.shades_upside_down(self.data)
        np.testing.assert_array_equal(shades.unpack_shades(turned), self.dots[::-1, ::-1])
        self.assertEqual(shades.shades_upside_down(turned), self.data)

    def test_damage_is_noticed(self):
        for at in (0, 4, 9, 12, 60011):
            broken = bytearray(self.data)
            broken[at] ^= 1
            with self.assertRaises(ValueError):
                shades.unpack_shades(bytes(broken))
        self.assertFalse(shades.is_shades(self.data[:-1]))
        self.assertFalse(shades.is_shades(bytes(30000)))

    def test_the_shades_match_what_the_frame_does(self):
        """The number of a shade says which ink and which pulse, also in the firmware."""
        table = json.loads((Path(shades.__file__).parent / "shades_a.json").read_text(encoding="utf-8"))
        rows = table["shades"]
        self.assertEqual(len(rows), 16)
        self.assertEqual([rows[i]["ink"] for i in shades.INKS], ["black", "white", "yellow", "red"])
        self.assertEqual([rows[i]["pulse"] for i in shades.INKS], [0] * 4)
        self.assertEqual({row["pulse"] for row in rows}, set(range(10)))
        self.assertEqual(len({(row["ink"], row["pulse"]) for row in rows}), 16)


@unittest.skipUnless(shades.available(), "there is no C compiler here")
class ShadesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.photo = picture()
        cls.dots = shades.quantize_shades(cls.photo.tobytes())

    def test_the_same_photo_gives_the_same_image(self):
        again = shades.quantize_shades(self.photo.tobytes())
        np.testing.assert_array_equal(again, self.dots)

    def test_greys_and_reds_have_shading(self):
        for rows in (slice(5, 70), slice(80, 145)):
            steps = [lightness(self.dots, rows, slice(x, x + 60)) for x in (20, 120, 220, 320)]
            self.assertEqual(steps, sorted(steps))
            self.assertGreater(steps[-1] - steps[0], 12)

    def test_no_light_dots_inside_a_red_part(self):
        light = [shades.WHITE, shades.YELLOW, shades.shade("black", "K8 60 W8")]
        inside = self.dots[85:140, 40:360]
        self.assertLess(np.isin(inside, light).mean(), 0.01)
        self.assertGreater(
            np.isin(inside, [i for i, s in enumerate(shades.SHADES) if s[0] == "red"]).mean(), 0.7
        )

    def test_pure_inks_stay_clean(self):
        photo = self.photo.copy()
        for i, colour in enumerate(PALETTE):
            photo.paste(tuple(colour), (100 * i, 0, 100 * i + 50, 40))
        dots = shades.quantize_shades(photo.tobytes())
        for i, ink in enumerate(shades.INKS):
            self.assertEqual(set(dots[:40, 100 * i : 100 * i + 50].ravel().tolist()), {ink})

    def test_the_preview_is_upright(self):
        flat = Image.open(io.BytesIO(shades.preview_shades(self.dots)))
        self.assertEqual(flat.size, (400, 300))
        self.assertEqual(
            flat.convert("RGB").getpixel((7, 200)), tuple(shades.PREVIEW_COLOURS[self.dots[200, 7]])
        )
        self.assertEqual(Image.open(io.BytesIO(shades.preview_shades(self.dots, True))).size, (300, 400))


def quick(rgb: bytes) -> np.ndarray:
    """Stands in for the search: the numbers follow the picture, and it takes no time."""
    pixels = np.frombuffer(rgb, np.uint8).reshape(300, 400, 3)
    return (pixels.sum(-1) // 48).astype(np.uint8)


class ScreenTests(Paired, unittest.TestCase):
    """A frame that can draw 16 shades and says so, as firmware 0.1.14 does."""

    def setUp(self):
        super().setUp()
        for name, stand_in in (("quantize_shades", quick), ("available", lambda: True)):
            change = patch.object(shades, name, stand_in)
            change.start()
            self.addCleanup(change.stop)
        self.wall = self.add()
        self.frame.wake()  # it gets its key now
        self.held = ""

    def photo(self, image=None, **extra):
        files = {"file": ("a.png", png(image or picture((800, 600))), "image/png")}
        reply = self.client.post("/api/designs", data={"name": "Photo"}, files=files)
        self.assertLess(reply.status_code, 300, reply.text)
        return reply.json()["id"]

    def choose(self, **changes):
        cfg = {**self.device(self.wall)["settings"], **changes}
        reply = self.client.put(f"/api/devices/{self.wall}/settings", json=cfg)
        self.assertEqual(reply.status_code, 200, reply.text)

    def report(self, **extra):
        body = {"battery_pct": 80, "fw_version": "0.1.14", "photo16": True, **extra}
        reply = self.lan.post(f"/api/v1/device/{self.frame.id}/status", json=body, headers=self.frame.auth())
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def fetch(self, able=True, **query):
        """What the frame gets: its image, or None when it already has it."""
        headers = {**self.frame.auth(), **({"If-None-Match": self.held} if self.held else {})}
        query |= {"photo16": "1"} if able else {}
        reply = self.lan.get(f"/api/v1/device/{self.frame.id}/frame", params=query, headers=headers)
        if reply.status_code == 304:
            return None
        self.assertEqual(reply.status_code, 200, reply.text)
        self.held = reply.headers["ETag"]
        data = self.lan.get(reply.json()["url"]).content
        self.assertEqual(self.held, etag_of(data))
        self.assertEqual(reply.json().get("photo16", False), len(data) == 60012)
        return data

    def ready(self, **changes):
        self.report()
        self.choose(photo16=True, **changes)
        item = self.photo()
        self.show(self.wall, item)
        return item

    def test_off_until_it_is_chosen(self):
        self.report()
        self.show(self.wall, self.photo())
        self.assertFalse(self.device(self.wall)["settings"]["photo16"])
        self.assertEqual(len(self.fetch()), 30000)
        self.assertFalse(self.report()["config"]["photo16"])
        self.choose(photo16=True)
        self.assertTrue(self.report()["config"]["photo16"])
        self.assertEqual(len(self.fetch()), 60012)

    def test_the_frame_gets_it_once(self):
        self.ready()
        data = self.fetch()
        self.assertEqual(shades.pack_shades(shades.unpack_shades(data)), data)
        self.assertIsNone(self.fetch())
        self.assertFalse(self.device(self.wall)["waiting_for_checkin"])

    def test_the_photo_is_laid_out_as_in_four_inks(self):
        self.ready()
        wanted = quick(shades.scale_photo_linear(picture((800, 600)), (400, 300)).tobytes())
        np.testing.assert_array_equal(shades.unpack_shades(self.fetch()), wanted)

    def test_upside_down_and_portrait(self):
        self.ready()
        upright = self.fetch()
        self.choose(rotate_180=True)
        self.assertEqual(self.fetch(), shades.shades_upside_down(upright))
        self.choose(rotate_180=False, orientation="portrait")
        crop = picture((800, 600)).crop((175, 0, 625, 600))
        wanted = quick(shades.scale_photo_linear(crop, (300, 400)).rotate(90, expand=True).tobytes())
        np.testing.assert_array_equal(shades.unpack_shades(self.fetch()), wanted)
        self.assertEqual(Image.open(io.BytesIO(self.preview())).size, (300, 400))

    def test_a_frame_that_cannot_now_gets_four_inks(self):
        self.ready()
        self.assertEqual(len(self.fetch(able=False)), 30000)
        # Once it can, the better image follows.
        self.assertEqual(len(self.fetch()), 60012)
        # A battery that runs low is no reason to draw the same photo again.
        self.assertIsNone(self.fetch(able=False))

    def test_firmware_that_does_not_know_it(self):
        self.report()
        self.choose(photo16=True)
        self.report(photo16=None)
        self.show(self.wall, self.photo())
        self.assertEqual(len(self.fetch(able=False)), 30000)
        self.assertFalse(self.device(self.wall)["photo16"])

    def test_after_three_failures_the_app_stops_too(self):
        self.ready()
        self.assertEqual(len(self.fetch()), 60012)
        self.report(photo16_stopped=True)
        self.assertEqual(len(self.fetch()), 30000)
        self.assertTrue(self.device(self.wall)["photo16_stopped"])
        self.assertFalse(self.device(self.wall)["photo16_shown"])
        # The answer to this report makes the frame forget it, so turning it on again works at once.
        self.choose(photo16=False)
        self.report(photo16_stopped=True)
        self.choose(photo16=True)
        self.assertEqual(len(self.fetch()), 60012)

    def test_turning_it_off_brings_four_inks_back(self):
        self.ready()
        self.fetch()
        self.choose(photo16=False)
        self.assertEqual(len(self.fetch()), 30000)

    def test_only_photos(self):
        self.ready()
        note = {"name": "Note", "template_id": "text", "values": '{"text": "Hi"}'}
        text = self.client.post("/api/designs/template", data=note)
        self.assertLess(text.status_code, 300, text.text)
        self.show(self.wall, text.json()["id"])
        self.assertEqual(len(self.fetch()), 30000)

    def test_a_photo_split_over_screens_stays_in_four_inks(self):
        item = self.ready()
        other = self.client.post("/api/devices", json={"name": "Other", "case_color": "black"}).json()["id"]
        assignment = {"type": "item", "item_id": item, "slice": {"count": 2}}
        reply = self.client.post(
            "/api/devices/assign", json={"device_ids": [self.wall, other], "assignment": assignment}
        )
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(len(self.fetch()), 30000)

    def test_identify_comes_first(self):
        self.ready()
        self.fetch()
        self.client.post(f"/api/devices/{self.wall}/identify")
        self.assertEqual(len(self.fetch()), 30000)
        self.assertEqual(len(self.fetch()), 60012)

    def test_the_label_of_an_update_comes_first(self):
        self.ready()
        with patch("eink_studio.frame_updates.Updates.starts_now", lambda *_: True):
            self.assertEqual(len(self.fetch()), 30000)

    def test_a_slow_computer_sends_four_inks_first(self):
        self.report()
        self.choose(photo16=True)
        with patch.object(photo16, "_worker") as worker, patch("eink_studio.frame_server.PHOTO16_WAIT", 0.01):
            worker.submit.return_value = Future()  # still busy
            self.show(self.wall, self.photo())
            self.assertEqual(len(self.fetch()), 30000)
        photo16._jobs.clear()
        self.assertEqual(len(self.fetch()), 60012)

    def test_without_the_search_or_after_a_mistake(self):
        with patch.object(shades, "available", lambda: False):
            self.ready()
            self.assertEqual(len(self.fetch()), 30000)
        with patch.object(photo16, "design_shades", side_effect=ValueError), self.assertLogs(level="ERROR"):
            self.assertIsNone(self.fetch())

    def test_it_is_made_once_for_every_screen(self):
        item = self.ready()
        self.fetch()
        folder = self.settings.data_dir / "designs" / item
        with patch.object(shades, "quantize_shades", side_effect=AssertionError):
            self.show(self.wall, item)
            self.assertIsNone(self.fetch())
        # Another framing is another picture.
        old = (folder / "shades-landscape.bin").read_bytes()
        design = json.loads((folder / "design.json").read_text())
        framing = {"landscape": {"cx": 0.2, "cy": 0.2, "zoom": 2}}
        made = panels.design_shades(folder, {**design, "crop": framing})
        self.assertNotEqual(made.frame, old)

    def test_bluetooth_brings_four_inks_but_leaves_a_good_photo(self):
        self.ready()
        device = get_device(self.settings, self.wall)
        visit = self.lan.app.state.visits._visit
        _, image, _ = asyncio.run(visit(self.wall, {"photo16": True}))
        self.assertEqual(len(image), 30000)
        self.fetch()
        report = {"etag": self.held, "photo16": True}
        _, image, remember = asyncio.run(visit(device["id"], report))
        self.assertEqual((image, remember["in_16"], remember["image"]), (b"", True, None))
        self.assertTrue(self.device(self.wall)["on_panel"]["confirmed"])
        self.assertEqual(self.panel(), self.pixels(self.preview()))

    def preview(self):
        return self.client.get(f"/api/devices/{self.wall}/preview").content

    def test_the_preview_shows_what_the_frame_has(self):
        self.ready()
        photo16.prepare(self.settings, get_device(self.settings, self.wall))
        photo16._worker.submit(lambda: None).result(20)
        folder = self.settings.data_dir / "devices" / self.wall
        in_16, in_four = (folder / "photo16.png").read_bytes(), (folder / "preview.png").read_bytes()
        self.assertTrue(self.device(self.wall)["photo16_shown"])  # it gets them at its next visit
        self.assertEqual(self.preview(), in_16)
        self.fetch(able=False)
        self.assertFalse(self.device(self.wall)["photo16_shown"])
        self.assertEqual(self.preview(), in_four)
        self.fetch()
        self.assertEqual(self.preview(), in_16)

    def panel(self):
        """What *Save as PNG* gives."""
        reply = self.client.get(f"/api/devices/{self.wall}/panel-image")
        self.assertEqual(reply.status_code, 200, reply.text)
        return self.pixels(reply.content)

    @staticmethod
    def pixels(data):
        image = Image.open(io.BytesIO(data)).convert("RGB")
        return image.size, image.tobytes()

    def test_the_saved_panel_has_the_shades(self):
        self.ready()
        for hangs in (
            {},
            {"rotate_180": True},
            {"orientation": "portrait"},
            {"rotate_180": False, "orientation": "portrait"},
        ):
            self.choose(**hangs)
            self.fetch()
            self.assertFalse(self.device(self.wall)["on_panel"]["confirmed"])
            self.assertEqual(self.panel(), self.pixels(self.preview()), hangs)
            self.assertIsNone(self.fetch())
            self.assertTrue(self.device(self.wall)["on_panel"]["confirmed"])
            self.assertEqual(self.panel(), self.pixels(self.preview()), hangs)

    def test_settings(self):
        cfg = self.device(self.wall)["settings"]
        reply = self.client.put(f"/api/devices/{self.wall}/settings", json={**cfg, "photo16": "yes"})
        self.assertEqual(reply.status_code, 422)
        # A screen from before this setting.
        old = {key: value for key, value in cfg.items() if key != "photo16"}
        update_device(self.settings, self.wall, {"settings": old})
        self.assertFalse(self.device(self.wall)["settings"]["photo16"])


if __name__ == "__main__":
    unittest.main()
