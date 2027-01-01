"""A frame that knows what comes next in its playlist shows it by itself, exactly as the app would."""

from __future__ import annotations

import io
import itertools
import struct
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "eink_studio" / "app"), str(Path(__file__).parent)]

import test_on_time  # noqa: E402
from test_photo16 import picture, png, quick  # noqa: E402
from test_on_time import Clock  # noqa: E402

from eink_studio import ahead, insights, photo16  # noqa: E402
from eink_studio.devices import get_device  # noqa: E402
from eink_studio.on_panel import etag_of  # noqa: E402
from eink_studio.render import shades  # noqa: E402

PRESSES = itertools.count(1)  # a frame gives every press a number of its own


class Ahead:
    """What firmware 0.1.15 does with a list, in short (plan_core.h, ahead.c)."""

    def __init__(self, test, screen):
        self.test, self.frame, self.screen = test, test.frame, screen
        self.shelf, self.turns, self.name, self.count, self.panel = {}, [], "", 0, None
        self.repeat = 0

    def get(self, path, **headers):
        return self.test.lan.get(path, headers={**self.frame.auth(), **headers})

    def visit(self, most=99, press=None, photos=False, **report):
        """Returns the seconds until the next one."""
        home, etag = f"/api/v1/device/{self.frame.id}", {"If-None-Match": self.panel} if self.panel else {}
        photos = "&photo16=1" if photos else ""
        button = f"&button={press}&button_event_id={next(PRESSES)}" if press else ""
        reply = self.get(f"{home}/frame?ahead=1{photos}{button}", **etag)
        self.test.assertIn(reply.status_code, (200, 304), reply.text)
        self.repainted = reply.status_code == 200
        if self.repainted:
            data = self.test.lan.get(reply.json()["url"]).content
            self.panel = etag_of(data)
        self.look_ahead(reply.headers.get("X-Ahead"), home, most)
        body = {"fw_version": "0.1.15", "double_press": True, "battery_pct": 61, "etag": self.panel, **report}
        if self.count:
            body["ahead"] = f"{self.name}:{self.count}"
        reply = self.test.lan.post(f"{home}/status", json=body, headers=self.frame.auth())
        self.test.assertEqual(reply.status_code, 200, reply.text)
        self.answer = reply.json()
        return self.answer["next_poll_s"]

    def look_ahead(self, name, home, most):
        if not name:
            self.name, self.turns, self.count = "", [], 0
            return
        data = self.get(f"{home}/ahead").content
        version, count, _, self.repeat = struct.unpack_from(">BBHI", data)
        self.test.assertEqual((version, len(data)), (1, 8 + 21 * count))
        self.turns, self.name = [], name
        for i in range(count):
            wait, image, photo = struct.unpack_from(">I16sB", data, 8 + 21 * i)
            image = image.hex()
            if image not in self.shelf:
                if most == 0:
                    break
                most -= 1
                self.shelf[image] = self.get(f"{home}/ahead/{image}").content
                self.test.assertEqual(etag_of(self.shelf[image]), f'"{image}"')
                self.test.assertEqual(len(self.shelf[image]) == 30000, not photo)
            self.turns.append((Clock.moment + timedelta(seconds=wait), f'"{image}"'))
        self.count = len(self.turns)


class Playlists(test_on_time.OnTime):
    fast = False  # the app has more turns than the frame shows

    """With the clock, items and playlists of the tests about being on time, but not those tests again."""

    def setUp(self):
        super().setUp()
        for module in (ahead,):
            clock = patch.object(module, "datetime", Clock)
            clock.start()
            self.addCleanup(clock.stop)
        self.screen = self.add()
        self.frame.wake()
        self.me = Ahead(self, self.screen)
        self.settings_to(checkin_minutes=60)

    def settings_to(self, **values):
        path = f"/api/devices/{self.screen}/settings"
        now = get_device(self.settings, self.screen)["settings"]
        reply = self.client.put(path, json={**now, **values})
        self.assertEqual(reply.status_code, 200, reply.text)

    def items(self, *words):
        return [self.text(w) for w in words]

    def planned(self):
        """When the turns are, without the little that the frame is told to be late."""
        turns = get_device(self.settings, self.screen)["ahead"]["turns"]
        return [datetime.fromisoformat(turn["at"]) for turn in turns]

    def pass_time(self, until):
        """The app looks every few seconds, so a little after each moment. Only the looks that matter are done."""
        start = Clock.moment.replace(minute=Clock.moment.minute // 5 * 5, second=0)
        grid = [start + timedelta(minutes=5 * n) for n in range(1, 300)]
        for moment in sorted({*self.planned(), *(grid if self.fast else [])}):
            if Clock.moment < moment + timedelta(seconds=7) <= until:
                Clock.moment = moment + timedelta(seconds=7)
                self.tick()
        Clock.moment = until

    def follow(self, turns=None):
        """Every turn of the frame is what the app shows at that moment."""
        for at, etag in list(self.me.turns)[:turns]:
            self.pass_time(at)
            self.assertEqual(etag_of(self.on_screen(self.screen)), etag, at)
            self.me.panel = etag


for name in [n for n in dir(test_on_time.OnTime) if n.startswith("test_")]:
    setattr(Playlists, name, None)


class LooksAhead(Playlists):
    def test_it_goes_on_by_itself_and_the_app_agrees(self):
        self.playlist(self.items("A", "B", "C"), [self.screen], seconds=3600)
        self.tick()
        wait = self.me.visit()
        self.assertEqual(self.me.count, 48)
        self.assertEqual(len(self.me.shelf), 3)
        self.assertEqual(wait, 7200, "it leaves out a visit, and still looks for something new")
        self.follow(5)
        self.me.visit()
        self.assertFalse(self.me.repainted, "the picture on it is the one the app has")
        self.assertGreater(self.me.repeat, 0)

    def test_the_app_counts_what_the_frame_shows_by_itself(self):
        first, second = self.items("A", "B")
        self.playlist([first, second], [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        self.follow(1)
        row = self.row(self.screen)
        self.assertEqual((row["current_item"]["id"], row["waiting_for_checkin"]), (second, False))
        self.assertEqual(row["on_panel"]["confirmed"], False)
        self.assertEqual(row["ahead"]["images"], 2)
        panel = self.client.get(f"/api/devices/{self.screen}/panel-image")
        self.assertEqual(panel.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(panel.content)).size, (400, 300))
        shown = insights.read(self.settings, 7, {})["total"]["playlists"]
        self.assertEqual([p["items"][second]["shown"] for p in shown.values()], [1])

    def away(self, until):
        """The app is off; the frame goes on by itself. Then the app is back."""
        for at, etag in self.me.turns:
            if at <= until:
                self.me.panel = etag
        Clock.moment = until
        self.tick()

    def in_step(self):
        """The frame visits, and nothing changes on its panel."""
        self.assertEqual(etag_of(self.on_screen(self.screen)), self.me.panel)
        self.me.visit()
        self.assertFalse(self.me.repainted)

    def test_the_app_was_away_and_goes_on_where_the_frame_is(self):
        """On a real frame the app went on where it had stopped, and took the frame two items back."""
        self.settings_to(checkin_minutes=5)
        first, second, third, last = self.items(*"1234")
        self.playlist([first, second, third, last], [self.screen], seconds=300)
        self.tick()
        self.me.visit()
        self.follow(1)
        self.away(Clock.moment + timedelta(minutes=16))
        self.assertEqual(self.row(self.screen)["current_item"]["id"], first)
        self.assertEqual(self.row(self.screen)["waiting_for_checkin"], False)
        self.in_step()
        # The turns after it come at the moments the frame already had.
        self.assertEqual([at.minute % 5 for at in self.planned()[:4]], [0] * 4)
        self.follow(5)

    def test_away_with_every_kind_of_playlist(self):
        items = self.items(*"ABCDE")
        lunch = {items[2]: {"when": {"from": "12:15", "to": "13:00"}}}
        kinds = {
            "shuffled": {"order": "shuffled"},
            "hours": {"item_settings": lunch, "quiet_start": "22:00", "quiet_end": "07:00"},
            "own times": {"item_settings": {items[0]: {"seconds": 7200}}},
        }
        for name, more in kinds.items():
            for hours in (1.2, 5.3, 23.4, 30.1):
                with self.subTest(name, hours=hours):
                    self.to("07:30")
                    self.playlist(items, [self.screen], seconds=3600, **more)
                    self.tick()
                    self.me.visit()
                    self.away(Clock.moment + timedelta(hours=hours))
                    self.in_step()

    def test_away_for_longer_than_the_list(self):
        self.playlist(self.items(*"ABC"), [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        self.me.turns += [(at + timedelta(seconds=self.me.repeat), etag) for at, etag in self.me.turns]
        self.away(Clock.moment + timedelta(hours=70.2))
        self.in_step()

    def test_away_when_the_frame_could_not_go_on(self):
        """What the frame did not have yet comes next, also when its time is long over."""
        a, b, live, d = self.items("A", "B", "Live", "D")
        path = self.settings.data_dir / "designs" / live / "design.json"
        path.write_text(path.read_text().replace('"template": "text"', '"template": "countdown"'))
        self.playlist([a, b, live, d], [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        self.assertEqual(self.me.count, 1)
        self.away(Clock.moment + timedelta(hours=9))
        self.assertEqual(self.row(self.screen)["current_item"]["id"], live)
        self.tick()
        self.assertEqual(self.row(self.screen)["current_item"]["id"], live)

    def test_a_frame_that_waits_for_the_app_misses_nothing(self):
        first, second, third = self.items(*"ABC")
        self.playlist([first, second, third], [self.screen], seconds=3600)
        self.tick()
        Clock.moment += timedelta(hours=9)
        self.tick()
        self.assertEqual(self.row(self.screen)["current_item"]["id"], second)

    def test_a_shorter_time_does_not_skip_items(self):
        items = self.items(*"ABCDE")
        playlist = self.playlist(items, [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        Clock.moment += timedelta(minutes=50)
        body = {"name": "Day", "design_ids": items, "target_device_ids": [self.screen]}
        reply = self.client.put(f"/api/playlists/{playlist}", json={**body, "interval_seconds": 600})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.tick()
        self.assertEqual(self.row(self.screen)["current_item"]["id"], items[1])

    def test_portrait_and_upside_down(self):
        self.settings_to(orientation="portrait", rotate_180=True)
        self.playlist(self.items("A", "B"), [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        for at, etag in self.me.turns[:3]:
            self.pass_time(at)
            self.me.panel = etag
            self.me.visit()
            self.assertFalse(self.me.repainted)

    def test_a_shuffled_list_is_the_same_on_both_sides(self):
        self.playlist(self.items(*"ABCDE"), [self.screen], seconds=5400, order="shuffled")
        self.tick()
        self.me.visit()
        self.follow(12)

    def test_days_hours_and_quiet_hours(self):
        a, b, c = self.items("A", "B", "Lunch")
        self.playlist(
            [a, b, c],
            [self.screen],
            seconds=7200,
            item_settings={c: {"when": {"from": "12:15", "to": "13:00"}}},
            quiet_start="22:00",
            quiet_end="07:00",
        )
        self.tick()
        self.me.visit()
        moments = [at.strftime("%H:%M") for at in self.planned()]
        self.assertEqual(moments.count("12:15"), len({at.date() for at in self.planned()}))
        self.assertFalse([m for m in moments if m < "07:00" or m >= "22:00"], moments)
        self.assertEqual(self.me.repeat, 0)
        self.follow(8)

    def test_the_night_of_the_frame(self):
        self.fast = True
        self.settings_to(night={"from": "23:00", "to": "06:00"})
        self.playlist(self.items("A", "B", "C"), [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        self.assertFalse({at.hour for at in self.planned()} & {23, 0, 1, 2, 3, 4, 5})
        self.follow(20)

    def test_a_playlist_faster_than_the_frame_looks(self):
        self.fast = True
        self.playlist(self.items(*"ABCDEFG"), [self.screen], seconds=300)
        self.tick()
        self.me.visit()
        gaps = [b[0] - a[0] for a, b in zip(self.me.turns, self.me.turns[1:], strict=False)]
        self.assertGreaterEqual(min(gaps), timedelta(minutes=60))
        self.follow(4)

    def test_it_stops_where_the_app_cannot_know(self):
        a, b, live = self.items("A", "B", "Live")
        path = self.settings.data_dir / "designs" / live / "design.json"
        path.write_text(path.read_text().replace('"template": "text"', '"template": "countdown"'))
        self.playlist([a, b, live], [self.screen], seconds=3600)
        self.tick()
        wait = self.me.visit()
        self.assertEqual(self.me.count, 1)
        self.assertAlmostEqual(wait, 7200 + 82, delta=40)  # just after the live one begins

    def test_a_rule_with_a_time_ends_the_list(self):
        a, b, news = self.items("A", "B", "News")
        self.playlist([a, b], [self.screen], seconds=1800)
        reply = self.client.post(
            "/api/rules",
            json={
                "name": "News",
                "trigger": {"type": "time", "at": "09:10"},
                "design_id": news,
                "target_device_ids": [self.screen],
                "duration": 600,
            },
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        self.settings_to(checkin_minutes=30)
        self.tick()
        self.me.visit()
        self.assertEqual([at.strftime("%H:%M") for at in self.planned()], ["08:00", "08:30", "09:00"])
        self.assertEqual(self.me.repeat, 0)

    def test_images_come_in_parts(self):
        self.playlist(self.items(*"ABCDEF"), [self.screen], seconds=3600)
        self.tick()
        wait = self.me.visit(most=1)
        self.assertEqual(self.me.count, 1)
        self.assertAlmostEqual(wait, 7200 + 82, delta=5)  # the second turn needs a visit
        self.me.visit(most=2)
        self.assertEqual(self.me.count, 3)
        self.me.visit()
        self.assertEqual(self.me.count, 48)

    def test_nothing_else_changes(self):
        """A screen with one item, one with something temporary, and older firmware visit as before."""
        only = self.items("Only")
        self.show(self.screen, only[0])
        self.assertEqual(self.me.visit(), 3600)
        self.assertEqual(self.me.count, 0)
        self.playlist(self.items("A", "B"), [self.screen], seconds=3600)
        self.tick()
        reply = self.me.get(f"/api/v1/device/{self.frame.id}/frame")
        self.assertNotIn("X-Ahead", reply.headers)
        self.me.visit()
        self.assertGreater(self.me.count, 0)
        self.client.post(f"/api/devices/{self.screen}/identify")
        self.me.visit()
        self.assertEqual(self.me.count, 0)

    def test_a_visit_over_bluetooth_keeps_or_ends_it(self):
        items = self.items("A", "B", "C")
        playlist = self.playlist(items, [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        told = f"{self.me.name}:{self.me.count}"
        report = {"fw_version": "0.1.15", "double_press": True, "battery_pct": 60, "ahead": told}
        self.follow(2)
        answer = self.over_bluetooth({**report, "etag": self.me.panel})
        self.assertNotIn("ahead", answer)
        self.assertEqual(answer["next_poll_s"], 7200)
        self.assertTrue(get_device(self.settings, self.screen)["ahead"])
        body = {"name": "Day", "design_ids": items[:1] + items[2:], "interval_seconds": 3600}
        reply = self.client.put(
            f"/api/playlists/{playlist}", json={**body, "target_device_ids": [self.screen]}
        )
        self.assertEqual(reply.status_code, 200, reply.text)
        answer = self.over_bluetooth({**report, "etag": self.me.panel})
        self.assertIs(answer["ahead"], False)
        self.assertIsNone(get_device(self.settings, self.screen)["ahead"])

    def over_bluetooth(self, report):
        import asyncio

        visits = self.lan.app.state.visits
        return asyncio.run(visits._visit(self.screen, report))[0]

    def test_only_the_frame_itself_gets_them(self):
        self.playlist(self.items("A", "B"), [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        home = f"/api/v1/device/{self.frame.id}/ahead"
        image = next(iter(self.me.shelf))
        for path in (home, f"{home}/{image}"):
            self.assertEqual(self.lan.get(path).status_code, 401)
        for name in ("0" * 32, "..%2f..%2fstate", "plan"):
            self.assertEqual(self.me.get(f"{home}/{name}").status_code, 404)

    def test_images_no_longer_needed_go(self):
        items = self.items("A", "B", "C")
        self.playlist(items, [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        folder = ahead.folder(self.settings, self.screen)
        with patch.object(ahead, "KEEP", 2):
            self.client.delete(f"/api/designs/{items[0]}")
            self.tick()
            self.me.visit()
        self.assertEqual(len(list(folder.glob("*.bin"))), 2)

    def test_photos_in_16_shades(self):
        for name, stand_in in (("quantize_shades", quick), ("available", lambda: True)):
            change = patch.object(shades, name, stand_in)
            change.start()
            self.addCleanup(change.stop)
        self.settings_to(photo16=True, rotate_180=True)
        photos = []
        for side in (600, 640, 700):
            file = {"file": ("a.png", png(picture((800, side))), "image/png")}
            photos.append(self.client.post("/api/designs", data={"name": "Photo"}, files=file).json()["id"])
        self.playlist([*photos, *self.items("Words")], [self.screen], seconds=3600)
        self.tick()
        self.me.visit(photo16=True)
        self.me.visit(photos=True, photo16=True)
        self.assertEqual(sorted({len(image) for image in self.me.shelf.values()}), [30000, 60012])
        for at, etag in self.me.turns[:4]:
            self.pass_time(at)
            self.me.panel = etag
            self.me.visit(photos=True, photo16=True)
            self.assertFalse(self.me.repainted, at)
        # A battery that is too low for it: the same photos in four inks.
        self.me.visit(photo16=True)
        self.assertEqual({len(self.me.shelf[etag.strip('"')]) for _, etag in self.me.turns}, {30000})

    def test_a_slow_computer_gives_a_shorter_list(self):
        self.playlist(self.items(*"ABCD"), [self.screen], seconds=3600)
        self.tick()
        plan = ahead.make(self.settings, self.screen, Clock.moment, False, patience=-1)
        self.assertIsNone(plan)
        photo16._worker.submit(lambda: None).result(20)  # what is left is made in the background
        plan = ahead.make(self.settings, self.screen, Clock.moment, False, patience=-1)
        self.assertEqual(len(plan["turns"]), 48)

    def test_a_press_is_not_kept_waiting_and_moves_the_list(self):
        self.playlist(self.items("A", "B", "C"), [self.screen], seconds=3600)
        self.tick()
        self.me.visit()
        self.assertEqual(self.planned()[0].strftime("%H:%M"), "08:30")
        self.to("07:50")
        self.me.visit(press="right")
        self.assertTrue(self.me.repainted)
        self.assertEqual(self.planned()[0].strftime("%H:%M"), "08:50")
        self.follow(3)

    def test_it_is_quick(self):
        """The frame waits for this with its radio on."""
        import time

        self.playlist(self.items(*"ABCDEFGHIJKLMNOPQRSTUVWXYZ"), [self.screen], seconds=300)
        self.tick()
        self.me.visit()
        start = time.perf_counter()
        ahead.make(self.settings, self.screen, Clock.moment, False)
        self.assertLess(time.perf_counter() - start, 2)


if __name__ == "__main__":
    unittest.main()
