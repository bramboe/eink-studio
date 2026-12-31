"""What a frame shows beside its content: the battery icon, and its status when someone asks for it."""

from __future__ import annotations

import asyncio
import io
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "eink_studio" / "app"), str(Path(__file__).parent)]

from test_ahead import Playlists  # noqa: E402
from test_child_lock import Locked, bordered, on_panel  # noqa: E402
from test_live_refresh import START, RefreshTests as Live  # noqa: E402
from test_photo16 import ScreenTests as Photos  # noqa: E402
from test_wifi_frames import Paired  # noqa: E402

from eink_studio import ha_client, low_battery, refresh, status_screen  # noqa: E402
from eink_studio.devices import get_device, update_device  # noqa: E402
from eink_studio.on_panel import etag_of  # noqa: E402
from eink_studio.render import PANEL_COLORS, battery_icon, shades, upside_down  # noqa: E402

BLACK, WHITE, YELLOW, RED = range(4)
RED_FRAME = bytes([0xFF]) * 30000
PLATE = (400 - 8 - 38 + 2, 8 + 12)  # the white beside the battery, halfway down


def has_icon(image):
    """On a red image only the plate is white."""
    x, y = PLATE
    return image.getpixel((x if image.width == 400 else x - 100, y)) == WHITE


class IconTests(unittest.TestCase):
    def test_when_it_comes_and_goes(self):
        for before, percent, charging, wanted in (
            (False, 21, None, False),
            (False, 20, None, True),
            (True, 25, False, True),
            (False, 25, False, False),
            (True, 30, False, True),
            (True, 31, False, False),
            (True, 5, True, False),
        ):
            with self.subTest(before=before, percent=percent, charging=charging):
                self.assertIs(low_battery.after(before, percent, charging), wanted)

    def test_it_is_in_the_top_right_corner(self):
        image = on_panel(battery_icon.with_battery(RED_FRAME))
        self.assertTrue(has_icon(image))
        white = [(x, y) for x in range(400) for y in range(300) if image.getpixel((x, y)) != RED]
        self.assertGreater(min(x for x, _ in white), 350)
        self.assertLess(max(y for _, y in white), 34)
        upright = on_panel(battery_icon.with_battery(RED_FRAME, portrait=True)).rotate(-90, expand=True)
        self.assertEqual(upright.size, (300, 400))
        self.assertTrue(has_icon(upright))

    def test_16_shades(self):
        red = shades.pack_shades([[shades.RED] * 400] * 300)
        image = shades.unpack_shades(battery_icon.with_battery(red))
        self.assertEqual(image[PLATE[1], PLATE[0]], shades.WHITE)
        self.assertEqual({int(image[y, x]) for x in range(300) for y in (0, 150, 299)}, {shades.RED})

    def test_the_picture_in_the_app_is_the_same(self):
        png = io.BytesIO()
        Image.new("RGB", (400, 300), PANEL_COLORS[RED]).save(png, "PNG")
        shown = Image.open(io.BytesIO(battery_icon.on_preview(png.getvalue()))).convert("RGB")
        panel = on_panel(battery_icon.with_battery(RED_FRAME))
        self.assertEqual(
            [shown.getpixel((x, y)) for x in range(340, 400) for y in range(40)],
            [PANEL_COLORS[panel.getpixel((x, y))] for x in range(340, 400) for y in range(40)],
        )


class LowBatteryTests(Locked, Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wall = self.add()
        self.frame.wake()
        self.show(self.wall, self.item("red"))

    def test_it_comes_with_an_early_visit_and_goes_on_the_charger(self):
        self.report(battery_pct=40)
        self.assertFalse(has_icon(self.look()))
        self.assertEqual(
            self.report(battery_pct=18)["next_poll_s"], 60
        )  # the image went out before the report
        self.assertTrue(self.device(self.wall)["battery_low_shown"])
        self.assertTrue(has_icon(self.look()))
        self.assertEqual(self.preview(self.wall).getpixel(PLATE), PANEL_COLORS[WHITE])
        self.assertGreater(self.report(battery_pct=18)["next_poll_s"], 60)
        self.assertEqual(self.report(battery_pct=19, charging=True)["next_poll_s"], 60)
        self.assertFalse(has_icon(self.look()))
        self.assertFalse(self.device(self.wall)["battery_low_shown"])

    def test_beside_the_border_and_upside_down(self):
        self.lock(self.wall)
        self.report(battery_pct=10)
        image = self.look()
        self.assertTrue(bordered(image) and has_icon(image))
        self.lock(self.wall, rotate_180=True)
        self.assertTrue(has_icon(self.look().rotate(180)))

    def test_a_report_without_a_battery_changes_nothing(self):
        self.report(battery_pct=10)
        self.report(battery_pct=None)
        self.assertTrue(self.device(self.wall)["battery_low_shown"])

    def test_not_on_a_simulated_screen(self):
        update_device(self.settings, "simulator", {"battery_low": True})
        self.assertFalse(self.device("simulator")["battery_low_shown"])


class AheadTests(Locked, Playlists):
    def test_the_images_of_later_have_the_icon(self):
        self.playlist(self.items("A", "B", "C"), [self.screen], seconds=3600)
        self.me.visit(battery_pct=60)
        before = {etag for _, etag in self.me.turns}
        for _ in range(2):
            self.me.visit(battery_pct=15)
        self.assertTrue(self.me.turns)
        self.assertFalse(before & {etag for _, etag in self.me.turns})
        for at, etag in list(self.me.turns)[:3]:
            self.pass_time(at)
            self.assertEqual(etag_of(battery_icon.with_battery(self.on_screen(self.screen))), etag)


class PhotoTests(Photos):
    def test_a_photo_in_16_shades_has_the_icon(self):
        self.ready()
        self.report(battery_pct=12)
        self.assertTrue(get_device(self.settings, self.wall)["battery_low"])
        self.assertEqual(shades.unpack_shades(self.fetch())[PLATE[1], PLATE[0]], shades.WHITE)


class StatusTests(Locked, Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.wall = self.add()
        self.frame.wake()
        self.show(self.wall, self.item("red"))
        cfg = self.device(self.wall)["settings"]
        cfg["button"]["single"] = {"action": "show_status"}
        self.client.put(f"/api/devices/{self.wall}/settings", json=cfg)
        self.frame.wake()

    def test_a_press_shows_it_and_the_content_comes_back(self):
        content = self.frame.panel
        self.frame.tap("right")
        self.assertEqual(self.frame.wake(), 200)
        self.assertNotEqual(self.frame.panel, content)
        colours = set(on_panel(self.frame.panel).getdata())
        self.assertTrue({BLACK, WHITE} <= colours)
        self.assertEqual(self.frame.sleep, status_screen.STAYS_FOR)
        self.assertTrue(self.device(self.wall)["waiting_for_checkin"])
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual(self.frame.panel, content)
        self.assertGreater(self.frame.sleep, 600)
        self.assertFalse(self.device(self.wall)["waiting_for_checkin"])

    def test_asked_from_the_app_and_at_night(self):
        cfg = {**self.device(self.wall)["settings"], "night": {"from": "00:00", "to": "23:59"}}
        self.client.put(f"/api/devices/{self.wall}/settings", json=cfg)
        reply = self.client.post(
            f"/api/devices/{self.wall}/press",
            json={"press": "single", "try_action": {"action": "show_status"}},
        )
        self.assertEqual(reply.status_code, 200, reply.text)
        self.frame.wake()
        self.assertEqual(self.frame.sleep, status_screen.STAYS_FOR)

    def test_it_is_upright_however_the_frame_hangs(self):
        cfg = self.device(self.wall)["settings"]
        update_device(self.settings, self.wall, {"status_asked": "2026-12-31T12:00:00+00:00"})
        now = START
        with patch("eink_studio.frame_server.datetime") as clock:
            clock.now.return_value.astimezone.return_value = now
            wanted = status_screen.frame(self.settings, get_device(self.settings, self.wall), now)
        self.client.put(f"/api/devices/{self.wall}/settings", json={**cfg, "rotate_180": True})
        turned = get_device(self.settings, self.wall)
        self.assertEqual(status_screen.frame(self.settings, turned, now), wanted)
        with patch.object(status_screen, "frame", return_value=wanted):
            reply = self.lan.get(f"/api/v1/device/{self.frame.id}/frame", headers=self.frame.auth())
            self.assertEqual(self.lan.get(reply.json()["url"]).content, upside_down(wanted))

    def test_what_it_tells(self):
        rows = dict(status_screen.rows(self.settings, get_device(self.settings, self.wall), START))
        self.assertEqual(rows["Showing"], "red")
        self.assertEqual(rows["Battery"], "61%")
        self.assertEqual(rows["Wi-Fi"], "Excellent")
        self.assertEqual(rows["Firmware"], "0.9.17")
        self.assertEqual(status_screen.every(60), "Every hour")
        self.assertEqual(status_screen.every(360), "Every 6 hours")
        self.assertEqual(status_screen.every(90), "Every 90 minutes")
        now = datetime(2026, 12, 9, 12, tzinfo=timezone(timedelta(hours=1)))  # whatever zone the tests run in
        self.assertEqual(status_screen.when("2026-12-09T09:05:00+00:00", now), "10:05")
        self.assertEqual(status_screen.when("2026-12-07T09:05:00+00:00", now), "7 December, 10:05")
        self.assertIsNone(status_screen.when(None, now))

    def test_a_simulated_screen_shows_it_in_the_app(self):
        self.client.post(
            "/api/devices/simulator/press",
            json={"press": "single", "try_action": {"action": "show_status"}},
        )
        found = get_device(self.settings, "simulator")
        self.assertTrue(found["status_until"])
        self.assertFalse(found.get("status_asked"))


class RefreshNowTests(Live):
    def press(self, **changes):
        live = AsyncMock(return_value={**self.values, **changes})
        with patch.object(ha_client, "_live_values", live):
            with patch.object(ha_client, "_ha_api_post", AsyncMock(return_value=[])):
                asyncio.run(self.ask())
        return live.await_count

    async def ask(self):
        await refresh.refresh_shown(self.settings, "simulator")

    def test_a_press_asks_the_source_before_its_time(self):
        self.assertEqual(self.refresh(START), 0)  # not due yet
        self.assertEqual(self.press(items="Milk\nEggs"), 1)
        self.assertIn("Eggs", self.design()["config"]["items"])

    def test_the_parts_of_a_combination(self):
        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Both",
                "template_id": "combo",
                "values": json.dumps({"first": self.item, "second": self.item}),
            },
        )
        if saved.status_code != 201:
            self.fail(saved.text)
        self.client.post("/api/devices/simulator/show", json={"design_id": saved.json()["id"]})
        self.assertEqual(self.press(items="Cheese"), 1)

    def test_a_slow_source_does_not_keep_the_frame_waiting(self):
        async def slow(*args, **kwargs):
            await asyncio.sleep(0.2)
            return {**self.values, "items": "Late"}

        async def both():
            with patch.object(ha_client, "_live_values", slow), patch.object(refresh, "ASKED_WAITS", 0.01):
                await refresh.refresh_shown(self.settings, "simulator")
                self.assertNotIn("Late", self.design()["config"]["items"])
                await asyncio.sleep(0.6)

        asyncio.run(both())
        self.assertIn("Late", self.design()["config"]["items"])


for ours, theirs in ((PhotoTests, Photos), (RefreshNowTests, Live)):
    for name in [n for n in dir(theirs) if n.startswith("test_")]:
        setattr(ours, name, None)
del Photos, Playlists, Live, ours, theirs

if __name__ == "__main__":
    unittest.main()
