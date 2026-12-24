"""Playlists: items with their own days, hours and time, skipped when empty, in order or shuffled."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import playlist_turns as turns  # noqa: E402
from eink_studio import scheduler  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

ZONE = timezone(timedelta(hours=1))
MONDAY = datetime(2026, 12, 21, tzinfo=ZONE)
EVERY = [0, 1, 2, 3, 4, 5, 6]
MORNING = {"days": EVERY, "from": "06:00", "to": "11:00"}


def at(hour, minute=0, day=0):
    return MONDAY + timedelta(days=day, hours=hour, minutes=minute)


def playlist(ids="abc", own=None, **more):
    return {"id": "p", "design_ids": list(ids), "interval_seconds": 3600, "item_settings": own or {}, **more}


def design(item_id):
    return {"id": item_id, "template": "text"}


def play(pl, start, end, designs=design, record=None, shown=None, minutes=5):
    """What a screen shows between two moments: [(time, item)], each time it changes."""
    record, seen, now = record or {}, [], start
    while now < end:
        following = turns.turn(pl, designs, record, shown, now)
        if following:
            if following["item"] != shown:
                seen.append((now.strftime("%H:%M"), following["item"]))
            record, shown = following, following["item"]
        now += timedelta(minutes=minutes)
    return seen


class TurnTests(unittest.TestCase):
    def test_without_settings_items_go_round_as_before(self):
        self.assertEqual(
            play(playlist(), at(8), at(12)), [("08:00", "a"), ("09:00", "b"), ("10:00", "c"), ("11:00", "a")]
        )

    def test_days_and_hours_also_past_midnight(self):
        weekday = {"days": [0, 1, 2, 3, 4], "from": None, "to": None}
        self.assertTrue(turns.in_window(weekday, at(12, day=4)))
        self.assertFalse(turns.in_window(weekday, at(12, day=5)))
        self.assertTrue(turns.in_window(MORNING, at(6)))
        self.assertFalse(turns.in_window(MORNING, at(11)))
        friday_night = {"days": [4], "from": "22:00", "to": "02:00"}
        self.assertTrue(turns.in_window(friday_night, at(23, day=4)))
        self.assertTrue(turns.in_window(friday_night, at(1, day=5)))
        self.assertFalse(turns.in_window(friday_night, at(1, day=4)))
        self.assertFalse(turns.in_window(friday_night, at(23, day=5)))

    def test_an_item_starts_and_ends_with_its_hours(self):
        # The photo would stay for hours, but the weather comes when its hours begin and leaves when they end.
        pl = playlist("ab", {"a": {"seconds": 21600}, "b": {"when": MORNING, "seconds": 21600}})
        self.assertEqual(play(pl, at(4), at(14)), [("04:00", "a"), ("06:00", "b"), ("11:00", "a")])

    def test_items_with_the_same_hours_take_turns(self):
        pl = playlist("abc", {"b": {"when": MORNING}, "c": {"when": MORNING}})
        self.assertEqual(
            play(pl, at(5, 30), at(9, 30)),
            [("05:30", "a"), ("06:00", "b"), ("07:00", "c"), ("08:00", "a"), ("09:00", "b")],
        )

    def test_the_last_image_stays_when_nothing_is_planned(self):
        pl = playlist("ab", {"a": {"when": MORNING}, "b": {"when": MORNING}})
        self.assertEqual(play(pl, at(10), at(20)), [("10:00", "a")])
        self.assertEqual(play(pl, at(12), at(20)), [])

    def test_an_empty_item_is_skipped_and_returns(self):
        items = {"b": "Nothing on this list"}

        def designs(item_id):
            if item_id == "b":
                return {"id": "b", "template": "reminders", "config": {"items": items["b"]}}
            return design(item_id)

        pl = playlist("abc", {"b": {"skip_empty": True}})
        self.assertEqual([i for _, i in play(pl, at(8), at(11), designs)], ["a", "c", "a"])
        items["b"] = "Milk"
        self.assertEqual([i for _, i in play(pl, at(8), at(11), designs)], ["a", "b", "c"])
        # The list is finished while it is on the screen: it makes room at once.
        items["b"] = ""
        record = turns.place_record(pl, 1, at(8))
        self.assertEqual(turns.turn(pl, designs, record, "b", at(8, 5))["item"], "c")

    def test_what_counts_as_empty(self):
        for template, field, text, empty in (
            ("agenda", "events", "No events", True),
            ("agenda", "events", "24-12 10:00  Dentist", False),
            ("weekly_menu", "days", "—\n—\n—\n—\n—\n—\n—", True),
            ("weekly_menu", "days", "—\nSoup\n—\n—\n—\n—\n—", False),
            ("reminders", "items", "", True),
            ("text", "text", "", False),
        ):
            self.assertIs(
                turns.is_empty({"template": template, "config": {field: text}}), empty, (template, text)
            )

    def test_shuffled_shows_everything_once_per_round(self):
        pl = playlist("abcdef", order="shuffled")
        seen = [i for _, i in play(pl, at(0), at(18), minutes=30)]
        self.assertEqual(sorted(seen[:6]), list("abcdef"))
        self.assertEqual(sorted(seen[6:12]), list("abcdef"))
        self.assertTrue(all(a != b for a, b in zip(seen, seen[1:])))

    def test_an_item_shown_by_hand_stays_for_its_time(self):
        pl = playlist("ab", {"b": {"when": MORNING}})
        record = turns.place_record(pl, 1, at(15), by_hand=True)
        self.assertEqual(play(pl, at(15), at(17), record=record, shown="b"), [("16:00", "a")])

    def test_a_removed_item_makes_room_for_the_one_after_it(self):
        record = {"playlist_id": "p", "index": 1, "item": "x", "last_at": at(8).isoformat()}
        self.assertEqual(turns.turn(playlist("ac"), design, record, "x", at(8, 5))["item"], "c")

    def test_what_comes_up_is_what_then_happens(self):
        for order in ("listed", "shuffled"):
            pl = playlist("abcd", {"b": {"when": MORNING}, "c": {"seconds": 7200}}, order=order)
            record = turns.turn(pl, design, {}, None, at(3))
            for _ in range(12):
                moment, item = turns.coming_up(
                    pl, design, record, record["item"], turns._last_at(record, MONDAY)
                )
                before = turns.turn(pl, design, record, record["item"], moment - timedelta(seconds=1))
                self.assertTrue(before is None or before["item"] == record["item"])
                record = turns.turn(pl, design, record, record["item"], moment)
                self.assertEqual(record["item"], item)
        alone = playlist("a")
        self.assertIsNone(turns.coming_up(alone, design, turns.place_record(alone, 0, at(8)), "a", at(9)))

    def test_the_button_skips_what_may_not_show(self):
        pl = playlist("abc", {"b": {"when": MORNING}})
        record = turns.place_record(pl, 0, at(15))
        self.assertEqual(turns.step(pl, design, record, "a", at(15, 5))["item"], "c")
        self.assertEqual(turns.step(pl, design, record, "c", at(15, 5), back=True)["item"], "a")


class PlaylistApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.folder.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        self.items = [self.add(name) for name in ("One", "Two", "Three")]
        self.screen = self.client.get("/api/devices").json()[0]["id"]

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.folder.cleanup()

    def add(self, name):
        data = {"name": name, "template_id": "text", "values": "{}"}
        return self.client.post("/api/designs/template", data=data).json()["id"]

    def save(self, own=None, expect=201, **more):
        body = {"name": "Mine", "design_ids": self.items, "item_settings": own or {}, **more}
        response = self.client.post("/api/playlists", json=body)
        self.assertEqual(response.status_code, expect, response.text)
        return response.json()

    def tick(self, moment):
        with patch.object(scheduler, "datetime", wraps=datetime) as clock:
            # The app goes by the clock where it runs, whatever the time zone of this computer.
            clock.now.return_value = moment.replace(tzinfo=None).astimezone()
            asyncio.run(scheduler._schedule_tick(self.settings))
        return self.shown()

    def shown(self):
        return self.client.get("/api/devices").json()[0]["current_item"]["id"]

    def test_settings_are_checked_and_kept(self):
        one, two, _ = self.items
        saved = self.save(
            {
                one: {
                    "when": {"days": EVERY, "from": None, "to": None},
                    "seconds": None,
                    "skip_empty": False,
                },
                two: {"when": MORNING, "seconds": 1800, "skip_empty": True, "other": 1},
                "gone": {"seconds": 1800},
            },
            order="shuffled",
        )
        self.assertEqual(
            saved["item_settings"], {two: {"when": MORNING, "seconds": 1800, "skip_empty": True}}
        )
        # A caller that does not know these settings leaves them as they are.
        url = "/api/playlists/" + saved["id"]
        kept = self.client.put(url, json={"name": "New", "design_ids": self.items}).json()
        self.assertEqual((kept["order"], kept["item_settings"]), ("shuffled", saved["item_settings"]))
        self.client.delete("/api/designs/" + two)
        self.assertEqual(self.client.get("/api/playlists").json()[0]["item_settings"], {})
        for wrong in (
            {"when": {"days": []}},
            {"when": {"days": [7]}},
            {"when": {"days": [True]}},
            {"when": {"from": "06:00"}},
            {"when": {"from": "06:00", "to": "06:00"}},
            {"when": {"from": "6", "to": "7"}},
            {"when": "morning"},
            {"seconds": 5},
            {"seconds": "3600"},
            [],
        ):
            self.save({one: wrong}, expect=422)
        self.save(expect=422, order="random")

    def test_a_screen_follows_the_hours(self):
        one, two, three = self.items
        saved = self.save({one: {"when": MORNING}, two: {"seconds": 21600}, three: {"when": {"days": [6]}}})
        assign = {"device_ids": [self.screen], "assignment": {"type": "playlist", "playlist_id": saved["id"]}}
        self.assertEqual(self.client.post("/api/devices/assign", json=assign).status_code, 200)
        path = self.settings.data_dir / "playback.json"
        path.write_text(json.dumps({"screens": {}}))
        self.assertEqual(self.tick(at(5)), two)
        self.assertEqual(self.tick(at(6)), one)
        self.assertEqual(self.tick(at(7)), two)
        self.assertEqual(self.tick(at(13)), two)

    def test_the_app_says_what_comes_next(self):
        saved = self.save({self.items[1]: {"when": {"days": [(datetime.now().weekday() + 3) % 7]}}})
        assign = {"device_ids": [self.screen], "assignment": {"type": "playlist", "playlist_id": saved["id"]}}
        self.client.post("/api/devices/assign", json=assign)
        playback = self.client.get("/api/devices").json()[0]["playback"]
        self.assertEqual((playback["index"], playback["next_id"]), (0, self.items[2]))
        url = f"/api/devices/{self.screen}/"
        self.client.post(url + "playback", json={"action": "jump", "index": 1})
        asyncio.run(scheduler._schedule_tick(self.settings))
        self.assertEqual(self.shown(), self.items[1])  # chosen by hand, so it stays for now


if __name__ == "__main__":
    unittest.main()
