"""What was put on a screen gets there, also when the app looked away for a moment or the frame was asleep."""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "eink_studio" / "app"), str(Path(__file__).parent)]

from test_wifi_frames import Paired  # noqa: E402

from eink_studio import frame_server, refresh, scheduler  # noqa: E402
from eink_studio.wifi_frames import next_wake  # noqa: E402

TOMORROW = datetime.now().astimezone().replace(second=0, microsecond=0) + timedelta(days=1)


class Clock(datetime):
    moment = TOMORROW

    @classmethod
    def now(cls, tz=None):
        return cls.moment.astimezone(tz)


class OnTime(Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for module in (scheduler, frame_server):
            clock = patch.object(module, "datetime", Clock)
            clock.start()
            self.addCleanup(clock.stop)
        self.to("07:30")

    def to(self, clock, day=0):
        hour, minute, *second = map(int, clock.split(":"))
        Clock.moment = TOMORROW.replace(hour=hour, minute=minute, second=sum(second)) + timedelta(days=day)

    def tick(self, clock=None, day=0):
        if clock:
            self.to(clock, day)
        asyncio.run(scheduler._schedule_tick(self.settings))

    def text(self, words, name=None):
        values = json.dumps({"text": words})
        reply = self.client.post(
            "/api/designs/template", data={"name": name or words, "template_id": "text", "values": values}
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["id"]

    def picture(self, path):
        return self.client.get(path).content

    def of_item(self, item):
        return (self.settings.data_dir / "designs" / item / "frame.bin").read_bytes()

    def on_screen(self, screen):
        return self.picture(f"/api/devices/{screen}/frame")

    def row(self, screen):
        return next(d for d in self.client.get("/api/devices").json() if d["id"] == screen)

    def playlist(self, items, screens, seconds=3600, **more):
        body = {"name": "Day", "design_ids": items, "interval_seconds": seconds, "target_device_ids": screens}
        reply = self.client.post("/api/playlists", json={**body, **more})
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["id"]

    def rule(self, item, screens, at="08:00", duration=600):
        body = {"name": "R", "design_id": item, "target_device_ids": screens, "duration": duration}
        reply = self.client.post("/api/rules", json={**body, "trigger": {"type": "time", "at": at}})
        self.assertEqual(reply.status_code, 201, reply.text)

    # --- a change of an item

    def test_an_edited_item_changes_on_a_screen_that_plays_a_playlist(self):
        item = self.text("Old")
        self.playlist([item], ["simulator"])
        self.tick()
        before = self.on_screen("simulator")
        self.client.put(f"/api/designs/{item}", json={"config": {"text": "Something else"}})
        self.assertNotEqual(self.on_screen("simulator"), before)
        self.assertEqual(self.on_screen("simulator"), self.of_item(item))
        self.assertEqual(self.row("simulator")["assignment"]["type"], "playlist")

    def test_an_edited_item_keeps_its_part_on_each_screen(self):
        item = self.item("red")
        screens = [d["id"] for d in self.client.get("/api/devices").json()[:2]]
        split = {"type": "item", "item_id": item, "slice": {"count": 2}}
        reply = self.client.post("/api/devices/assign", json={"device_ids": screens, "assignment": split})
        self.assertEqual(reply.status_code, 200, reply.text)
        with patch("eink_studio.refresh.display_item") as show:
            self.client.put(f"/api/designs/{item}", json={"adjust": {"brightness": 20, "contrast": 0}})
        self.assertEqual([call.kwargs["slice_info"]["index"] for call in show.call_args_list], [0, 1])

    def live_item(self):
        with patch.object(refresh.ha_client, "_live_values", return_value={"text": "x"}):
            item = self.client.post(
                "/api/designs/template",
                data={"name": "Weather", "template_id": "weather", "values": "{}"},
            ).json()["id"]
        path = self.settings.data_dir / "designs" / item / "design.json"
        data = json.loads(path.read_text())
        data["source_refresh"] = {"enabled": True, "interval_minutes": 15, "weather_entity": "weather.home"}
        path.write_text(json.dumps(data))
        return item, path

    def refresh_while(self, happens, fails=False):
        async def answer(_settings, _template, shown, _refresh, _now):
            happens()
            if fails:
                raise ValueError("no answer")
            return {**shown, "temperature": "21"}

        with patch.object(refresh.ha_client, "_live_values", answer):
            self.tick()

    def test_an_edit_while_the_source_answers_is_kept(self):
        for fails in (False, True):
            with self.subTest(fails=fails):
                _, path = self.live_item()
                mine = {**json.loads(path.read_text()), "name": "Mine"}
                self.refresh_while(lambda path=path, mine=mine: path.write_text(json.dumps(mine)), fails)
                self.assertEqual(json.loads(path.read_text())["name"], "Mine")

    def test_an_item_deleted_while_the_source_answers_stays_away(self):
        for fails in (False, True):
            with self.subTest(fails=fails):
                item, path = self.live_item()
                self.refresh_while(lambda item=item: self.client.delete(f"/api/designs/{item}"), fails)
                self.assertFalse(path.parent.exists())

    # --- rules

    def test_a_time_rule_catches_up_after_the_app_was_away(self):
        base, item = self.text("Base"), self.text("Bag")
        self.playlist([base], ["simulator"])
        self.rule(item, ["simulator"])
        self.tick("07:59")
        self.assertEqual(self.row("simulator")["current_item"]["id"], base)
        self.tick("08:04")
        self.assertEqual(self.row("simulator")["current_item"]["id"], item)
        self.tick("08:14")
        self.assertEqual(self.row("simulator")["current_item"]["id"], base)
        self.tick("08:15")  # once is enough
        self.assertEqual(self.row("simulator")["current_item"]["id"], base)

    def test_a_time_rule_that_is_much_too_late_waits_for_the_next_day(self):
        base, item = self.text("Base"), self.text("Bag")
        self.playlist([base], ["simulator"])
        self.rule(item, ["simulator"])
        self.tick("08:20")
        self.assertEqual(self.row("simulator")["current_item"]["id"], base)
        self.tick("08:00", day=1)
        self.assertEqual(self.row("simulator")["current_item"]["id"], item)

    def test_a_short_rule_waits_for_a_sleeping_frame_and_then_gets_its_time(self):
        screen = self.add()
        base, item = self.text("Base"), self.text("Bag")
        self.playlist([base], [screen])
        self.rule(item, [screen])
        self.tick("07:50")
        self.frame.wake()
        self.tick("08:00")
        self.tick("08:25")  # past its ten minutes, but the frame has not seen it
        self.frame.wake()
        self.assertEqual(self.frame.panel, self.of_item(item))
        self.assertLess(abs(self.frame.sleep - 600), 30)  # back in time to take it off
        self.tick("08:34")
        self.assertEqual(self.row(screen)["current_item"]["id"], item)
        self.tick("08:35")
        self.frame.wake()
        self.assertEqual(self.frame.panel, self.of_item(base))

    def test_a_frame_that_stays_away_does_not_keep_the_rule_forever(self):
        screen = self.add()
        base, item = self.text("Base"), self.text("Bag")
        self.playlist([base], [screen])
        self.rule(item, [screen])
        self.tick("08:00")
        self.tick("09:05")
        self.assertEqual(self.row(screen)["current_item"]["id"], item)
        self.tick("09:10")
        self.assertEqual(self.row(screen)["current_item"]["id"], base)

    # --- a message from Home Assistant, and an item

    def test_a_message_leaves_after_its_time_and_fills_no_library(self):
        base = self.text("Base")
        self.playlist([base], ["simulator"])
        self.tick()
        for number in range(6):
            self.to(f"{8 + number}:00")
            reply = self.client.post(
                "/api/notify",
                json={"message": f"Laundry {number}", "target_device_ids": ["simulator"], "minutes": 30},
            )
            self.assertEqual(reply.status_code, 201, reply.text)
            self.assertEqual(self.on_screen("simulator"), self.of_item(reply.json()["design"]["id"]))
            self.tick(f"{8 + number}:29")
            self.assertEqual(self.row("simulator")["current_item"]["name"], "Message from Home Assistant")
            self.tick(f"{8 + number}:30")
            self.assertEqual(self.row("simulator")["current_item"]["id"], base)
        names = [d["name"] for d in self.client.get("/api/designs").json()]
        self.assertEqual(names.count("Message from Home Assistant"), 1)

    def test_a_message_does_not_change_the_one_on_another_screen(self):
        first, second = [d["id"] for d in self.client.get("/api/devices").json()[:2]]
        self.client.post("/api/notify", json={"message": "For one", "target_device_ids": [first]})
        before = self.on_screen(first)
        self.client.post("/api/notify", json={"message": "For the other", "target_device_ids": [second]})
        self.assertEqual(self.on_screen(first), before)
        self.assertNotEqual(self.on_screen(second), before)

    def test_a_message_says_what_is_wrong_before_it_changes_anything(self):
        for wrong in ({"minutes": 0}, {"minutes": True}, {"minutes": 1441}, {"target_device_ids": []}):
            reply = self.client.post("/api/notify", json={"message": "Hi", **wrong})
            self.assertEqual(reply.status_code, 422, wrong)
        reply = self.client.post("/api/notify", json={"message": "Hi", "target_device_ids": ["gone"]})
        self.assertEqual(reply.status_code, 404)
        self.assertEqual([d for d in self.client.get("/api/designs").json() if "Message" in d["name"]], [])

    def test_showing_an_item_from_home_assistant_takes_the_screen_out_of_its_playlist(self):
        base, item = self.text("Base"), self.text("Other")
        playlist = self.playlist([base], ["simulator"])
        self.client.post("/api/devices/simulator/show", json={"item_id": item})
        saved = next(p for p in self.client.get("/api/playlists").json() if p["id"] == playlist)
        self.assertEqual(saved["target_device_ids"], [])
        self.client.put(f"/api/playlists/{playlist}", json={**saved, "name": "New name"})
        self.assertEqual(self.row("simulator")["current_item"]["id"], item)

    # --- the next visit of a frame

    def wakes(self, screen, seconds, minutes=30, hours=8):
        """How often a frame comes in eight hours, and how long a change waits for it at most."""
        settings = self.row(screen)["settings"]
        self.client.post(f"/api/devices/{screen}/settings", json={**settings, "checkin_minutes": minutes})
        items = [self.text(f"Page {n}") for n in range(3)]
        self.to("00:00")
        self.playlist(items, [screen], seconds)
        end, visits, late = Clock.moment + timedelta(hours=hours), 0, 0
        while Clock.moment < end:
            visit, due = Clock.moment, self.row(screen).get("playback", {}).get("next_at")
            if due and datetime.fromisoformat(due) <= visit:
                late = max(late, (visit - datetime.fromisoformat(due)).total_seconds())
                Clock.moment = min(visit, datetime.fromisoformat(due) + timedelta(seconds=15))
                self.tick()  # the app looks every fifteen seconds
                Clock.moment = visit
            self.frame.wake()
            visits += 1
            shown = json.loads((self.settings.data_dir / "playback.json").read_text())["screens"][screen]
            self.assertEqual(self.frame.panel, self.of_item(shown["item"]))
            Clock.moment += timedelta(seconds=self.frame.sleep)
        return visits, late

    def test_a_frame_comes_just_after_each_change(self):
        screen = self.add()
        visits, late = self.wakes(screen, 3600)
        self.assertLessEqual(visits, 9)  # 16 with a visit every half hour
        self.assertTrue(0 < late < 60, late)

    def test_a_fast_playlist_does_not_wake_the_frame_more_often(self):
        screen = self.add()
        visits, _ = self.wakes(screen, 300)
        self.assertLessEqual(visits, 17)

    def test_live_items_keep_the_usual_visits(self):
        screen = self.add()
        item, _ = self.live_item()
        self.playlist([item, self.text("Other")], [screen])
        self.frame.wake()
        self.assertEqual(self.frame.sleep, 1800)

    def test_the_wake_up_is_planned(self):
        base = {"checkin_minutes": 30, "night": None}
        now = datetime(2026, 3, 1, 12, 0)
        for minutes, sure, expected in (
            (None, False, 1800),
            (10, False, 616),
            (45, False, 1800),
            (45, True, 2737),
            (61, True, 1800),
            (0, True, 60),
        ):
            change = None if minutes is None else now + timedelta(minutes=minutes)
            self.assertEqual(next_wake(base, now, change, sure), expected, (minutes, sure))
        night = {"checkin_minutes": 30, "night": {"from": "23:00", "to": "07:00"}}
        late = datetime(2026, 3, 1, 22, 40)
        self.assertEqual(next_wake(night, late, late + timedelta(minutes=50), True), (8 * 60 + 20) * 60)


if __name__ == "__main__":
    unittest.main()
