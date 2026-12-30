"""What is on the panel of a frame: what it reports, and the picture of it."""

import io
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eink_studio import on_panel  # noqa: E402
from eink_studio.render import HEIGHT, PANEL_COLORS, WIDTH, unpack  # noqa: E402
from eink_studio.render.frame_screens import SCREENS, own_screen  # noqa: E402
from test_wifi_frames import Paired  # noqa: E402

ASSETS = Path(__file__).resolve().parents[2] / "firmware/picpak/main/assets"


def seen_from_the_front(frame):
    """The colours of a frame buffer as a picture."""
    colours = bytes(part for code in unpack(frame) for part in PANEL_COLORS[code])
    return Image.frombytes("RGB", (WIDTH, HEIGHT), colours)


class OnPanel(Paired):
    """Drives a frame with firmware 0.1.13, which draws after the visit."""

    def setUp(self):
        super().setUp()
        self.screen = self.add()
        self.coming = None
        self.own = {}  # a screen of its own, as it goes into the report

    def visit(self, draws=True):
        """Fetch, report, and only then draw."""
        frame = self.frame
        if not frame.token:
            self.assertTrue(frame.pair())
        headers = frame.auth()
        if frame.etag and not self.own:
            headers["If-None-Match"] = frame.etag
        reply = self.lan.get(f"/api/v1/device/{frame.id}/frame", headers=headers)
        image = self.lan.get(reply.json()["url"]).content if reply.status_code == 200 else None
        self.report()
        if image and draws:
            frame.panel, frame.etag, self.own = image, reply.headers["ETag"], {}
        return reply.status_code

    def report(self):
        body = {"battery_pct": 61, "fw_version": "0.1.13"} | (self.own or {"etag": self.frame.etag})
        reply = self.lan.post(f"/api/v1/device/{self.frame.id}/status", json=body, headers=self.frame.auth())
        self.assertEqual(reply.status_code, 200, reply.text)

    def told(self):
        there = self.device(self.screen)["on_panel"]
        return there and (there["screen"], there["confirmed"])

    def picture(self, status=200):
        reply = self.client.get(f"/api/devices/{self.screen}/panel-image")
        self.assertEqual(reply.status_code, status, reply.text)
        if status != 200:
            return None
        self.assertEqual(reply.headers["content-type"], "image/png")
        return Image.open(io.BytesIO(reply.content)).convert("RGB")

    def assertSame(self, picture, other):
        self.assertEqual(picture.size, other.size)
        self.assertIsNone(ImageChops.difference(picture, other).getbbox())


class WifiTests(OnPanel, unittest.TestCase):
    def test_a_sent_image_is_confirmed_at_the_next_visit(self):
        self.assertIsNone(self.told())
        self.picture(404)
        self.show(self.screen, self.item("red"))
        self.visit()
        self.assertEqual(self.told(), (None, False))
        self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))
        self.assertEqual(self.visit(), 304)
        self.assertEqual(self.told(), (None, True))
        self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))

    def test_it_is_the_panel_and_not_what_the_screen_should_show(self):
        self.show(self.screen, self.item("red"))
        self.visit()
        self.visit()
        red = self.frame.panel
        self.show(self.screen, self.item("yellow"))
        self.assertTrue(self.device(self.screen)["waiting_for_checkin"])
        self.assertSame(self.picture(), seen_from_the_front(red))
        self.visit()
        self.assertNotEqual(self.frame.panel, red)
        self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))

    def test_an_image_that_was_not_drawn_is_not_on_the_panel(self):
        self.show(self.screen, self.item("red"))
        self.visit()
        self.visit()
        red = self.frame.panel
        self.show(self.screen, self.item("yellow"))
        self.visit(draws=False)
        self.report()  # a visit of its own, such as the one for an update
        self.assertEqual(self.told(), (None, True))
        self.assertSame(self.picture(), seen_from_the_front(red))
        self.own = {"screen": "unknown"}
        self.report()
        self.assertEqual(self.told(), ("unknown", True))
        self.picture(404)

    def test_the_charging_screen_stays_while_images_come(self):
        self.show(self.screen, self.item("red"))
        self.visit()
        self.own = {"screen": "charging", "value": "45%", "stays": True}
        for _ in range(2):
            self.assertEqual(self.visit(draws=False), 200)  # kept by the frame for after it
            self.assertEqual(self.told(), ("charging", True))
        self.assertSame(
            self.picture(), own_screen("charging", "PicPak 33:9E", "45%", "0.1.13").preview_image()
        )
        self.own = {}  # the cable is out, and the image is back without the app
        self.assertEqual(self.visit(), 304)
        self.assertEqual(self.told(), (None, True))
        self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))

    def test_another_own_screen_makes_way_for_the_image(self):
        self.show(self.screen, self.item("red"))
        self.own = {"screen": "battery"}
        self.visit()
        self.assertEqual(self.told(), (None, False))
        self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))

    def test_upright_however_the_frame_hangs(self):
        self.show(self.screen, self.item("red"))
        for rotate, orientation, size in (
            (True, "landscape", (400, 300)),
            (True, "portrait", (300, 400)),
            (False, "portrait", (300, 400)),
        ):
            settings = self.device(self.screen)["settings"] | {
                "rotate_180": rotate,
                "orientation": orientation,
            }
            reply = self.client.put(f"/api/devices/{self.screen}/settings", json=settings)
            self.assertEqual(reply.status_code, 200, reply.text)
            self.show(self.screen, self.photo())
            self.visit()
            shown = Image.open(io.BytesIO(self.client.get(f"/api/devices/{self.screen}/preview").content))
            self.assertEqual(shown.size, size)
            self.assertSame(self.picture(), shown.convert("RGB"))

    def photo(self):
        """Something that looks different from every side."""
        image = Image.new("RGB", (400, 300), "white")
        image.paste("red", (0, 0, 200, 60))
        image.paste("black", (0, 60, 40, 200))
        out = io.BytesIO()
        image.save(out, "PNG")
        reply = self.client.post(
            "/api/designs", data={"name": "Corner"}, files={"file": ("a.png", out.getvalue(), "image/png")}
        )
        return reply.json()["id"]

    def test_older_firmware_still_tells_which_image_it_has(self):
        self.show(self.screen, self.item("red"))
        self.frame.wake()
        self.assertEqual(self.told(), (None, False))
        self.assertEqual(self.frame.wake(), 304)
        self.assertEqual(self.told(), (None, True))
        self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))

    def test_only_a_few_images_are_kept(self):
        folder = self.settings.data_dir / "devices" / self.screen / "panel"
        for colour in ("red", "yellow", "black", "white", "red", "yellow"):
            self.show(self.screen, self.item(colour))
            self.visit()
            self.assertSame(self.picture(), seen_from_the_front(self.frame.panel))
            self.assertLessEqual(len(list(folder.iterdir())), on_panel.KEEP + 1)

    def test_a_strange_report_is_harmless(self):
        self.show(self.screen, self.item("red"))
        self.visit()
        for own in (
            {"etag": '"../../../devices"'},
            {"etag": 5, "screen": ["charging"]},
            {"screen": "../charging", "value": {"a": 1}},
            {"screen": "charging", "value": "é\n" * 400, "stays": "yes"},
        ):
            self.own = own
            self.report()
            self.assertIn(self.client.get(f"/api/devices/{self.screen}/panel-image").status_code, (200, 404))
        self.assertEqual(self.client.get("/api/devices/nobody/panel-image").status_code, 404)


class DrawingTests(unittest.TestCase):
    def test_the_firmware_has_the_screens_the_app_draws(self):
        self.assertEqual({f"screen_{name}.bin" for name in SCREENS}, {p.name for p in ASSETS.iterdir()})
        for name in SCREENS:
            self.assertEqual(own_screen(name).frame, (ASSETS / f"screen_{name}.bin").read_bytes(), name)


class OtherScreens(OnPanel, unittest.TestCase):
    def test_a_simulated_panel_has_it_at_once(self):
        self.show("simulator", self.item("red"))
        picture = self.client.get("/api/devices/simulator/panel-image")
        self.assertEqual(picture.content, self.client.get("/api/devices/simulator/preview").content)


if __name__ == "__main__":
    unittest.main()
