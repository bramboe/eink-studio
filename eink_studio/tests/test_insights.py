"""Insights: what counts, when, and the tips that follow from it."""

import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from test_wifi_frames import Paired

from eink_studio import insights
from eink_studio.insights_report import report


class InsightsTests(Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        # Long before and after the real time, which the rest of the app keeps using.
        self.now = datetime(2026, 3, 2, 10, 0).astimezone()
        clock = patch.object(insights, "_now", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def later(self, **time):
        self.now += timedelta(**time)

    def seen(self, days=7):
        reply = self.client.get(f"/api/insights?days={days}")
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def row(self, kind, key, days=7):
        return next(row for row in self.seen(days)[kind] if row["id"] == key)

    def playlist(self, device, *items, **more):
        reply = self.client.post(
            "/api/playlists",
            json={"name": "Day", "design_ids": list(items), "target_device_ids": [device], **more},
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        self.assign(device, reply.json()["id"])
        return reply.json()["id"]

    def assign(self, device, playlist):
        body = {"device_ids": [device], "assignment": {"type": "playlist", "playlist_id": playlist}}
        self.assertEqual(self.client.post("/api/devices/assign", json=body).status_code, 200)

    def step(self, device, action="next"):
        reply = self.client.post(f"/api/devices/{device}/playback", json={"action": action})
        self.assertEqual(reply.status_code, 200, reply.text)

    def test_a_refresh_counts_when_the_frame_takes_the_picture(self):
        device = self.add()
        self.frame.wake()
        before = self.row("screens", device)["refreshes"]
        red, black = self.item("red"), self.item("black")
        self.show(device, red)
        self.show(device, black)  # red was replaced before the frame came
        self.assertEqual(self.row("screens", device)["refreshes"], before)
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual(self.frame.wake(), 304)
        self.assertEqual(self.row("screens", device)["refreshes"], before + 1)
        self.assertEqual((self.row("items", red)["shown"], self.row("items", black)["shown"]), (0, 1))
        self.assertGreaterEqual(self.seen()["totals"]["causes"]["hand"], 1)

    def test_time_on_a_screen_goes_to_the_right_days(self):
        device, item = self.add(), self.item("red")
        self.show(device, item)
        self.now = self.now.replace(hour=23)
        self.frame.wake()
        self.later(hours=3)
        self.assertEqual(self.row("items", item)["seconds"], 3 * 3600)
        first, second = (
            json.loads((self.settings.data_dir / "insights" / f"2026-03-0{day}.json").read_text())
            for day in (2, 3)
        )
        on = [day["screens"][device]["items"][item]["seconds"] for day in (first, second)]
        self.assertEqual(on, [3600, 7200])

    def test_a_changed_item_is_new_content_and_not_shown_again(self):
        device = self.add()
        made = self.client.post(
            "/api/designs/template", data={"name": "Note", "template_id": "text", "values": '{"text": "A"}'}
        ).json()["id"]
        self.show(device, made)
        self.frame.wake()
        data = self.seen()["totals"]["causes"]["data"]
        self.client.put(f"/api/designs/{made}", json={"config": {"text": "B"}})
        self.assertEqual(self.frame.wake(), 200)
        row = self.row("items", made)
        self.assertEqual((row["shown"], row["edits"]), (1, 1))
        totals = self.seen()["totals"]
        self.assertEqual(totals["causes"]["data"], data + 1)
        self.assertEqual((totals["edits"], totals["edited"]["items"]), (1, 1))

    def test_playlist_turns_and_those_the_frame_never_saw(self):
        device = self.add()
        items = [self.item(colour) for colour in ("red", "black", "white")]
        playlist = self.playlist(device, *items)
        self.frame.wake()
        got = self.row("playlists", playlist)
        self.assertEqual((got["turns"], got["skipped"]), (1, 0))
        # The scheduler's way of going on: twice between two check-ins.
        from eink_studio.devices import display_item

        for item in items[1:]:
            design = json.loads((self.settings.data_dir / "designs" / item / "design.json").read_text())
            assignment = {"type": "playlist", "playlist_id": playlist}
            display_item(self.settings, device, design, assignment=assignment)
        self.frame.wake()
        got = self.row("playlists", playlist)
        self.assertEqual((got["turns"], got["skipped"]), (2, 1))
        self.assertEqual([row["shown"] for row in got["items"]], [1, 0, 1])
        self.assertEqual([row["skipped"] for row in got["items"]], [0, 1, 0])

    def test_missed_check_ins_battery_and_presses(self):
        device = self.add()
        with patch.object(insights, "_now", lambda: datetime.now().astimezone()):
            self.frame.wake()
            self.assertEqual(self.row("screens", device)["missed"], 0)
        interval = self.device(device)["settings"]["checkin_minutes"]
        with patch.object(
            insights, "_now", lambda: datetime.now().astimezone() + timedelta(minutes=4 * interval)
        ):
            self.frame.tap("right")
            self.frame.wake()
            row = self.row("screens", device)
        self.assertEqual((row["missed"], row["presses"]), (3, 1))
        for percent, charging in ((60, None), (62, None), (58, None), (90, None), (88, True), (87, None)):
            insights.battery(self.settings, device, percent, charging)
        # 61 to 58, then charged, then 88 to 87; the 62 was only noise.
        self.assertEqual(self.row("screens", device)["battery"], 4)

    def test_presses_by_kind_and_what_they_did(self):
        device = self.add()
        self.frame.wake()
        settings = self.device(device)["settings"]
        settings["button"]["double"] = {"action": "none"}
        self.client.put(f"/api/devices/{device}/settings", json=settings)
        for press in ("right", "right", "double", "refresh"):
            self.frame.tap(press)
            self.frame.wake(lost_answer=True)  # told twice, counted once
        self.client.post(
            f"/api/devices/{device}/press", json={"press": "single", "try_action": {"action": "none"}}
        )  # only tried out in the app
        row = self.row("screens", device)
        self.assertEqual(row["presses"], 4)
        long = settings["button"]["long"]["action"]
        self.assertEqual(
            row["buttons"], {"single": {"next_item": 2}, "double": {"none": 1}, "long": {long: 1}}
        )

    def test_the_period_and_the_one_before(self):
        insights.refreshed(self.settings, "gone", "x", {"cause": "rule", "rule": "r"})
        self.later(days=10)
        insights.refreshed(self.settings, "gone", "y", {"cause": "rule", "rule": "r"})
        week, month = self.seen(7), self.seen(30)
        self.assertEqual((week["totals"]["refreshes"], month["totals"]["refreshes"]), (1, 2))
        self.assertIsNone(week["totals"]["before"])  # counting began within it
        self.assertEqual(len(month["per_day"]), 30)
        self.later(days=7)
        self.assertEqual(self.seen(7)["totals"]["before"], 1)
        self.assertEqual(self.client.get("/api/insights?days=8").status_code, 422)
        self.later(days=400)
        self.assertEqual(self.seen(90)["totals"]["refreshes"], 0)
        insights.pressed(self.settings, "gone", "single", "next_item")
        kept = sorted(path.name for path in (self.settings.data_dir / "insights").glob("2026-*.json"))
        self.assertFalse([name for name in kept if name < "2026-03-20"], kept)

    def test_tips(self):
        device, old, shown = self.add(), self.item("red"), self.item("black")
        playlist = self.playlist(device, shown, interval_seconds=3600)
        rule = self.client.post(
            "/api/rules",
            json={
                "name": "Never",
                "design_id": shown,
                "trigger": {"type": "time", "at": "18:00"},
                "target_device_ids": [device],
            },
        ).json()["id"]
        self.frame.wake()
        self.assertEqual(self.seen()["tips"], [])
        self.later(days=61)
        reason = {"cause": "playlist", "playlist": playlist}
        for number in range(60):
            insights.refreshed(self.settings, device, f"item-{number}", reason)
        tips = {tip["kind"]: tip for tip in self.seen()["tips"]}
        self.assertEqual((tips["battery"]["playlist"], tips["battery"]["minutes"]), (playlist, 60))
        self.assertIn(old, tips["unused"]["items"])
        self.assertNotIn(shown, tips["unused"]["items"])  # on the screen now
        self.assertEqual(tips["rule"]["rule"], rule)
        insights.rule_ran(self.settings, rule)
        self.assertNotIn("rule", {tip["kind"] for tip in self.seen()["tips"]})

    def test_sources_photos_and_the_line_of_an_item(self):
        device, item = self.add(), self.item("red")
        for ok in [True] * 80 + [False] * 10:
            insights.updated(self.settings, item, "weather", ok)
        insights.photos_picked(self.settings, item, ["a", "b", "a"])
        self.show(device, item)
        self.frame.wake()
        seen = self.seen()
        self.assertEqual([(s["id"], s["ok"], s["failed"]) for s in seen["sources"]], [("weather", 80, 10)])
        self.assertEqual((self.row("items", item)["updates"], self.row("items", item)["failed"]), (80, 10))
        self.later(days=8)
        self.assertEqual([t["kind"] for t in self.seen(30)["tips"]], ["source"])
        line = self.client.get(f"/api/insights/items/{item}").json()
        self.assertEqual((line["shown"], line["last_screen"], line["playlists"]), (1, device, 0))
        self.assertEqual(self.client.get("/api/insights/items/nope").status_code, 404)

    def test_counting_never_stops_the_app(self):
        (self.settings.data_dir / "insights").write_text("in the way")
        device = self.add()
        self.show(device, self.item("red"))
        with self.assertLogs(insights._LOGGER, "ERROR"):
            self.assertEqual(self.frame.wake(), 200)

    def test_a_removed_screen_stops_counting(self):
        device, item = self.add(), self.item("red")
        self.show(device, item)
        self.frame.wake()
        self.later(hours=1)
        self.assertEqual(self.client.delete(f"/api/devices/{device}").status_code, 204)
        self.later(hours=5)
        self.assertEqual(self.row("items", item)["seconds"], 3600)
        self.assertNotIn(device, [row["id"] for row in report(self.settings, 7)["screens"]])


if __name__ == "__main__":
    unittest.main()
