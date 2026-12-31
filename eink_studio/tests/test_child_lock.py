"""The child lock: the frame does it, the app tells it to and shows it with a thin yellow border."""

from __future__ import annotations

import asyncio
import io
import json
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "eink_studio" / "app"), str(Path(__file__).parent)]

from test_ahead import Playlists  # noqa: E402
from test_photo16 import ScreenTests as Photos  # noqa: E402
from test_wifi_frames import Paired  # noqa: E402

from eink_studio.on_panel import etag_of  # noqa: E402
from eink_studio.render import PANEL_COLORS, shades, unpack, upside_down  # noqa: E402
from eink_studio.render.lock_border import on_preview, with_border  # noqa: E402

BLACK, WHITE, YELLOW, RED = range(4)
SIDES = [(0, 150), (399, 150), (200, 0), (200, 299)]  # the middle of every side


def on_panel(frame):
    return Image.frombytes("L", (400, 300), bytes(unpack(frame)))


def bordered(image):
    return {image.getpixel(at) for at in SIDES} == {YELLOW}


class BorderTests(unittest.TestCase):
    def check(self, image, yellow, black, inside):
        wide, high = image.size
        for x in range(wide):
            for y in range(high):
                edge = min(x, y, wide - 1 - x, high - 1 - y)
                wanted = yellow if edge < 3 else black if edge == 3 else inside
                if image.getpixel((x, y)) != wanted:
                    self.fail(f"{x}, {y}: {image.getpixel((x, y))}, not {wanted}")

    def test_four_colours(self):
        frame = with_border(bytes([0xFF]) * 30000)
        self.check(on_panel(frame), YELLOW, BLACK, RED)
        self.assertEqual(with_border(frame), frame)
        self.assertEqual(upside_down(frame), frame)

    def test_16_shades(self):
        red = shades.pack_shades([[shades.RED] * 400] * 300)
        frame = with_border(red)
        self.assertTrue(shades.is_shades(frame))
        image = Image.fromarray(shades.unpack_shades(frame))
        self.check(image, shades.YELLOW, shades.BLACK, shades.RED)
        self.assertEqual(shades.shades_upside_down(frame), frame)

    def test_the_picture_in_the_app(self):
        for size in ((400, 300), (300, 400)):
            png = io.BytesIO()
            Image.new("RGB", size, PANEL_COLORS[RED]).save(png, "PNG")
            image = Image.open(io.BytesIO(on_preview(png.getvalue())))
            self.assertEqual(image.size, size)
            self.check(image, *(PANEL_COLORS[ink] for ink in (YELLOW, BLACK, RED)))


class Locked:
    def lock(self, device, on=True, **more):
        cfg = {**self.device(device)["settings"], "child_lock": on, **more}
        reply = self.client.put(f"/api/devices/{device}/settings", json=cfg)
        self.assertEqual(reply.status_code, 200, reply.text)

    def report(self, knows=True, **extra):
        body = {"battery_pct": 80, "fw_version": "0.1.16", **({"child_lock": True} if knows else {}), **extra}
        path = f"/api/v1/device/{self.frame.id}/status"
        reply = self.lan.post(path, json=body, headers=self.frame.auth())
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def look(self):
        """What the frame gets now."""
        reply = self.lan.get(f"/api/v1/device/{self.frame.id}/frame", headers=self.frame.auth())
        data = self.lan.get(reply.json()["url"]).content
        self.assertEqual(reply.headers["ETag"], etag_of(data))
        return on_panel(data)

    def preview(self, device):
        image = Image.open(io.BytesIO(self.client.get(f"/api/devices/{device}/preview").content))
        return image.convert("RGB")


class ScreenTests(Locked, Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wall = self.add()
        self.frame.wake()
        self.show(self.wall, self.item("red"))

    def test_off_until_it_is_chosen(self):
        self.assertIs(self.report()["config"]["child_lock"], False)
        self.assertFalse(self.device(self.wall)["child_lock_shown"])
        self.assertEqual(self.look().getextrema(), (RED, RED))

    def test_the_visit_that_locks_the_button_brings_the_border(self):
        self.report()
        self.lock(self.wall)
        self.assertTrue(bordered(self.look()))
        self.assertIs(self.report()["config"]["child_lock"], True)
        self.assertEqual(self.preview(self.wall).getpixel((0, 0)), PANEL_COLORS[YELLOW])
        self.lock(self.wall, False)
        self.assertEqual(self.look().getextrema(), (RED, RED))
        self.assertIs(self.report()["config"]["child_lock"], False)
        self.assertEqual(self.preview(self.wall).getpixel((0, 0)), PANEL_COLORS[RED])

    def test_no_border_on_firmware_that_does_not_lock(self):
        self.report(knows=False)
        self.lock(self.wall)
        self.assertEqual(self.look().getextrema(), (RED, RED))
        self.assertFalse(self.device(self.wall)["child_lock_shown"])
        self.assertGreater(self.report(knows=False)["next_poll_s"], 60)
        # It was updated: the image is there already, so the border comes with an early visit.
        self.assertEqual(self.report()["next_poll_s"], 60)
        self.assertTrue(bordered(self.look()))
        self.assertGreater(self.report()["next_poll_s"], 60)

    def test_it_is_the_same_however_the_frame_hangs(self):
        self.report()
        self.lock(self.wall, rotate_180=True)
        self.assertTrue(bordered(self.look()))
        self.lock(self.wall, orientation="portrait")
        self.assertTrue(bordered(self.look()))
        preview = self.preview(self.wall)
        self.assertEqual(preview.size, (300, 400))
        self.assertEqual(preview.getpixel((299, 399)), PANEL_COLORS[YELLOW])

    def test_identify_stays_as_it_is(self):
        self.report()
        self.lock(self.wall)
        reply = self.client.post(f"/api/devices/{self.wall}/identify")
        self.assertLess(reply.status_code, 300, reply.text)
        self.assertFalse(bordered(self.look()))

    def test_over_bluetooth(self):
        self.lock(self.wall)
        visit = self.lan.app.state.visits._visit
        answer, image, _ = asyncio.run(visit(self.wall, {"child_lock": True}))
        self.assertIs(answer["config"]["child_lock"], True)
        self.assertFalse(bordered(on_panel(image)))
        # A report that had to be short leaves it out.
        _, image, _ = asyncio.run(visit(self.wall, {}))
        self.assertTrue(bordered(on_panel(image)))
        self.assertTrue(self.device(self.wall)["child_lock_shown"])

    def test_settings(self):
        cfg = self.device(self.wall)["settings"]
        for wrong in ({**cfg, "child_lock": 1}, {k: v for k, v in cfg.items() if k != "child_lock"}):
            reply = self.client.put(f"/api/devices/{self.wall}/settings", json=wrong)
            self.assertEqual(reply.status_code, 422)
        path = self.settings.data_dir / "devices.json"
        rows = json.loads(path.read_text())
        for row in rows:
            row["settings"].pop("child_lock", None)  # saved before there was a lock
        path.write_text(json.dumps(rows))
        self.assertIs(self.device(self.wall)["settings"]["child_lock"], False)

    def test_a_simulated_screen_has_no_lock(self):
        self.lock("simulator")
        self.assertFalse(self.device("simulator")["child_lock_shown"])


class AheadTests(Locked, Playlists):
    """What the frame shows by itself is what the app would send, with the border too."""

    def test_the_images_of_later_have_it(self):
        self.playlist(self.items("A", "B", "C"), [self.screen], seconds=3600)
        self.me.visit(child_lock=True)
        before = {etag for _, etag in self.me.turns}
        self.lock(self.screen)
        self.me.visit(child_lock=True)
        self.me.visit(child_lock=True)
        images = [self.me.shelf[etag.strip('"')] for _, etag in self.me.turns]
        self.assertTrue(images)
        self.assertTrue(all(bordered(on_panel(image)) for image in images))
        self.assertFalse(before & {etag for _, etag in self.me.turns})
        for at, etag in list(self.me.turns)[:3]:
            self.pass_time(at)
            self.assertEqual(etag_of(with_border(self.on_screen(self.screen))), etag)


class PhotoTests(Photos):
    def test_a_photo_in_16_shades_has_it(self):
        self.ready()
        self.report(child_lock=True)
        self.choose(child_lock=True)
        image = shades.unpack_shades(self.fetch())
        self.assertEqual({int(image[y, x]) for x, y in SIDES}, {shades.YELLOW})
        self.assertEqual(self.panel_edge(), PANEL_COLORS[YELLOW])

    def panel_edge(self):
        image = Image.open(io.BytesIO(self.client.get(f"/api/devices/{self.wall}/preview").content))
        return image.convert("RGB").getpixel((0, 0))


for name in [n for n in dir(Photos) if n.startswith("test_")]:
    setattr(PhotoTests, name, None)
del Photos, Playlists

if __name__ == "__main__":
    unittest.main()
