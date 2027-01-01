"""A playlist on a group: one place in the list, so photos run over the frames and change on all of them together."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "eink_studio" / "app"), str(Path(__file__).parent)]

import test_on_time  # noqa: E402
from test_ahead import Ahead, Playlists  # noqa: E402
from test_on_time import Clock  # noqa: E402
from test_wifi_frames import Frame  # noqa: E402

from eink_studio import scheduler, together  # noqa: E402
from eink_studio.devices import get_device  # noqa: E402
from eink_studio.on_panel import etag_of  # noqa: E402
from eink_studio.routes import devices  # noqa: E402
from eink_studio.storage import _read_json  # noqa: E402

LIVING, KITCHEN, BEDROOM = "simulator", "simulator-white", "simulator-blue"
SECOND = "AA:BB:CC:00:33:9F"


class GroupPlaylists(Playlists):
    """Two real frames, left and right, and the simulated screens of the app."""

    def setUp(self):
        super().setUp()
        clock = patch.object(devices, "datetime", Clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.left, self.left_frame = self.screen, self.me
        first, self.frame = self.frame, Frame(self.lan, mac=SECOND)
        self.frame.wake()
        body = {"kind": "wifi", "discovery_token": "wifi:" + SECOND, "name": "Right"}
        reply = self.client.post("/api/devices", json=body)
        self.assertEqual(reply.status_code, 201, reply.text)
        self.right = reply.json()["id"]
        self.frame.wake()
        self.right_frame = Ahead(self, self.right)
        self.frame = first
        self.set_to(self.right, checkin_minutes=60)

    def set_to(self, screen, **values):
        now = get_device(self.settings, screen)["settings"]
        reply = self.client.put(f"/api/devices/{screen}/settings", json={**now, **values})
        self.assertEqual(reply.status_code, 200, reply.text)

    def group(self, *ids, gap=0):
        body = {"name": "Sofa", "device_ids": list(ids), "gap_mm": gap}
        reply = self.client.post("/api/groups", json=body)
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()

    def assign(self, ids, playlist, across=True, status=200, **more):
        assignment = {"type": "playlist", "playlist_id": playlist}
        if across:
            assignment["slice"] = {"count": len(ids)}
        body = {"device_ids": ids, "assignment": assignment, **more}
        reply = self.client.post("/api/devices/assign", json=body)
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def together(self, items, ids, seconds=3600, **more):
        self.group(*ids)
        playlist = self.playlist(items, [], seconds, **more)
        self.assign(ids, playlist)
        return playlist

    def control(self, screen, **body):
        reply = self.client.post(f"/api/devices/{screen}/playback", json=body)
        self.assertEqual(reply.status_code, 200, reply.text)

    def shows(self, *ids):
        rows = {row["id"]: row for row in self.client.get("/api/devices").json()}
        return [(rows[id_]["current_item"] or {}).get("id") for id_ in ids]

    def places(self, *ids):
        kept = _read_json(self.settings.data_dir / "playback.json", {})["screens"]
        return [kept[id_] for id_ in ids]

    def in_one_place(self, *ids):
        first, *others = self.places(*ids)
        for other in others:
            self.assertEqual(other, first)
        return first

    def is_part(self, screen, item, index, count, gap=0):
        part = self.picture(f"/api/designs/{item}/preview-slice?index={index}&count={count}&gap={gap}")
        self.assertEqual(self.picture(f"/api/devices/{screen}/preview"), part)

    def photos(self):
        return [self.item(colour) for colour in ("red", "yellow", "black")]


for name in [n for n in dir(test_on_time.OnTime) if n.startswith("test_")]:
    setattr(GroupPlaylists, name, None)


class OnTheScreens(GroupPlaylists):
    def test_photos_run_over_the_group_and_the_rest_is_whole(self):
        photo, words = self.item("red"), self.text("Agenda")
        self.group(KITCHEN, LIVING, gap=30)
        playlist = self.playlist([photo, words], [])
        self.assign([LIVING, KITCHEN], playlist)
        for index, screen in enumerate((KITCHEN, LIVING)):
            self.is_part(screen, photo, index, 2, gap=30)
        self.tick("08:31")
        self.assertEqual(self.shows(LIVING, KITCHEN), [words, words])
        for screen in (LIVING, KITCHEN):
            self.assertEqual(self.on_screen(screen), self.of_item(words))
        self.tick("09:32")
        self.is_part(LIVING, photo, 1, 2, gap=30)

    def test_it_needs_a_group(self):
        playlist = self.playlist(self.photos(), [])
        self.assign([LIVING, KITCHEN], playlist, status=422)
        self.group(LIVING, KITCHEN)
        self.assign([LIVING, BEDROOM], playlist, status=422)
        # Whole on every screen: each goes through the playlist by itself, as without a group.
        self.assign([LIVING, KITCHEN], playlist, across=False)
        self.control(LIVING, action="jump", index=2)
        self.assertNotEqual(*self.shows(LIVING, KITCHEN))

    def test_a_shuffled_playlist_has_one_order_for_all(self):
        ids = [LIVING, KITCHEN, BEDROOM]
        self.together(self.photos() + self.items(*"ABCDE"), ids, order="shuffled")
        seen = self.shows(LIVING)
        for hour in range(20):
            self.tick(f"{(8 + hour) % 24:02}:31", day=(8 + hour) // 24)
            self.in_one_place(*ids)
            self.assertEqual(len(set(self.shows(*ids))), 1)
            seen.append(self.shows(LIVING)[0])
        self.assertEqual(len(set(seen[:8])), 8)

    def test_pausing_going_on_and_jumping_are_for_all(self):
        photos, ids = self.photos(), [LIVING, KITCHEN]
        self.together(photos, ids)
        self.control(KITCHEN, action="jump", index=2)
        self.assertEqual(self.shows(*ids), [photos[2]] * 2)
        self.in_one_place(*ids)
        self.control(LIVING, action="pause")
        self.assertTrue(self.row(KITCHEN)["paused"])
        self.tick("10:00")
        self.assertEqual(self.shows(*ids), [photos[2]] * 2)
        self.control(KITCHEN, action="resume")
        self.tick("10:01")
        self.assertEqual(self.shows(*ids), [photos[0]] * 2)
        pause = {"press": "single", "try_action": {"action": "toggle_pause"}}
        self.client.post(f"/api/devices/{LIVING}/press", json=pause)
        self.assertTrue(get_device(self.settings, KITCHEN)["paused"])

    def test_quiet_hours_of_one_are_for_all(self):
        photos, ids = self.photos(), [LIVING, KITCHEN]
        self.set_to(KITCHEN, quiet={"from": "08:00", "to": "09:00"})
        self.client.post(f"/api/devices/{KITCHEN}/refresh")
        self.together(photos, ids)
        self.tick("08:45")
        self.assertEqual(self.shows(*ids), [photos[0]] * 2)
        self.tick("09:01")
        self.assertEqual(self.shows(*ids), [photos[1]] * 2)

    def test_the_group_changes_while_it_plays(self):
        photos = self.photos()
        group = self.group(LIVING, KITCHEN)
        self.assign([LIVING, KITCHEN], self.playlist(photos, []))
        self.control(LIVING, action="jump", index=1)
        place = self.in_one_place(LIVING, KITCHEN)
        where = f"/api/groups/{group['id']}"
        # Another order and a space: other parts of the same photo, at the same place.
        self.client.patch(where, json={"device_ids": [KITCHEN, LIVING], "gap_mm": 20})
        self.is_part(KITCHEN, photos[1], 0, 2, gap=20)
        # One more joins where the others are, and is in the playlist from now on.
        reply = self.client.patch(where, json={"device_ids": [KITCHEN, LIVING, BEDROOM], "gap_mm": 0})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(self.in_one_place(LIVING, KITCHEN, BEDROOM), place)
        for index, screen in enumerate((KITCHEN, LIVING, BEDROOM)):
            self.is_part(screen, photos[1], index, 3)
        targets = self.client.get("/api/playlists").json()[0]["target_device_ids"]
        self.assertEqual(set(targets), {LIVING, KITCHEN, BEDROOM})
        # The group ends: everyone goes on by itself, with whole photos.
        self.assertEqual(self.client.delete(where).status_code, 204)
        self.assertEqual(self.on_screen(LIVING), self.of_item(photos[1]))
        self.control(LIVING, action="jump", index=0)
        self.assertEqual(self.shows(LIVING, KITCHEN), [photos[0], photos[1]])

    def test_something_for_a_while_on_one_screen(self):
        photos, ids, brief = self.photos(), [LIVING, KITCHEN], self.text("Brief")
        self.together(photos, ids)
        self.control(KITCHEN, action="temporary", item_id=brief, duration="manual")
        self.assertEqual(self.shows(*ids), [photos[0], brief])
        self.assertEqual(self.on_screen(KITCHEN), self.of_item(brief))
        self.tick("08:31")
        self.assertEqual(self.shows(*ids), [photos[1], brief])
        place = self.places(LIVING)[0]
        self.control(KITCHEN, action="return")
        self.assertEqual(self.in_one_place(*ids), place)
        self.is_part(KITCHEN, photos[1], 1, 2)
        # The same when the time of a rule is over.
        self.rule(brief, [LIVING], at="08:40")
        self.tick("08:40")
        self.assertEqual(self.shows(*ids), [brief, photos[1]])
        self.tick("09:32")
        self.assertEqual(self.shows(*ids), [photos[2]] * 2)
        self.is_part(LIVING, photos[2], 0, 2)
        self.in_one_place(*ids)

    def test_undo_brings_all_of_them_back_in_step(self):
        photos, ids = self.photos(), [LIVING, KITCHEN]
        self.together(photos, ids, order="shuffled")
        self.control(LIVING, action="jump", index=1)
        other = self.playlist([self.text("Else")], [])
        undo = self.assign(ids, other, across=False, offer_undo=True)["undo"]
        self.assertNotEqual(self.shows(LIVING), [photos[1]])
        self.assertEqual(self.client.post(f"/api/devices/assign/undo/{undo}").status_code, 200)
        for index, screen in enumerate(ids):
            self.is_part(screen, photos[1], index, 2)
        self.in_one_place(*ids)
        self.tick("08:31")
        self.assertEqual(len(set(self.shows(*ids))), 1)

    def test_one_screen_gets_something_else_and_joins_again(self):
        photos, ids, own = self.photos(), [LIVING, KITCHEN, BEDROOM], self.text("Own")
        playlist = self.together(photos, ids)
        self.show(KITCHEN, own)
        self.control(LIVING, action="jump", index=1)
        self.assertEqual(self.shows(*ids), [photos[1], own, photos[1]])
        self.is_part(BEDROOM, photos[1], 2, 3)
        self.assign([KITCHEN], playlist)
        self.is_part(KITCHEN, photos[1], 1, 3)
        self.in_one_place(*ids)

    def test_chosen_in_the_playlist_itself(self):
        photos, ids = self.photos(), [LIVING, KITCHEN]
        self.group(*ids)
        playlist = self.playlist(photos, ids)
        self.tick()
        for index, screen in enumerate(ids):
            self.is_part(screen, photos[0], index, 2)
        self.in_one_place(*ids)
        # Whole on every screen is a choice that stays, also when the playlist is saved again.
        self.assign(ids, playlist, across=False)
        body = {"name": "Other", "design_ids": photos, "interval_seconds": 3600, "target_device_ids": ids}
        self.assertEqual(self.client.put(f"/api/playlists/{playlist}", json=body).status_code, 200)
        self.assertIsNone((self.row(LIVING)["assignment"] or {}).get("slice"))

    def test_saving_the_playlist_leaves_something_for_a_while_alone(self):
        photos, ids, brief = self.photos(), [LIVING, KITCHEN], self.text("Brief")
        playlist = self.together(photos, ids)
        self.control(LIVING, action="temporary", item_id=brief, duration="manual")
        body = {"name": "Other", "design_ids": photos, "interval_seconds": 3600, "target_device_ids": ids}
        self.assertEqual(self.client.put(f"/api/playlists/{playlist}", json=body).status_code, 200)
        self.assertEqual(self.row(LIVING)["assignment"]["item_id"], brief)
        self.control(LIVING, action="return")
        self.is_part(LIVING, photos[0], 0, 2)
        self.in_one_place(*ids)

    def test_a_photo_that_is_deleted_makes_place_on_all_of_them(self):
        photos, ids = self.photos(), [LIVING, KITCHEN]
        self.together(photos, ids)
        self.control(LIVING, action="jump", index=1)
        self.assertLess(self.client.delete(f"/api/designs/{photos[1]}").status_code, 300)
        self.tick()
        self.assertEqual(self.shows(*ids), [photos[2]] * 2)
        self.in_one_place(*ids)

    def test_the_button_can_choose_another_playlist_for_all(self):
        photos, ids = self.photos(), [LIVING, KITCHEN]
        self.together(photos[:1], ids)
        other = self.playlist(photos[1:], [])
        switch = {"action": "switch_playlist", "playlist_id": other}
        self.client.post(f"/api/devices/{KITCHEN}/press", json={"press": "long", "try_action": switch})
        for index, screen in enumerate(ids):
            self.is_part(screen, photos[1], index, 2)
        self.in_one_place(*ids)

    def test_an_edited_item_keeps_its_place(self):
        photo, words, ids = self.item("red"), self.text("Old"), [LIVING, KITCHEN]
        self.together([words, photo], ids)
        self.client.put(f"/api/designs/{words}", json={"config": {"text": "New"}})
        self.assertEqual(self.on_screen(KITCHEN), self.of_item(words))
        self.control(LIVING, action="jump", index=1)
        adjust = {"adjust": {"brightness": 20, "contrast": 0}}
        self.assertEqual(self.client.put(f"/api/designs/{photo}", json=adjust).status_code, 200)
        self.is_part(KITCHEN, photo, 1, 2)


class OnTheFrames(GroupPlaylists):
    def visit_both(self, later=0):
        self.left_frame.visit()
        Clock.moment += timedelta(minutes=later)
        self.right_frame.visit()

    def moments(self, screen):
        turns = (get_device(self.settings, screen).get("ahead") or {}).get("turns") or []
        return [(turn["at"], turn["item"]) for turn in turns]

    def both_follow(self, turns):
        """At every moment both frames show by themselves what the app says, and that is the same item."""
        self.assertEqual(self.moments(self.left)[:turns], self.moments(self.right)[:turns])
        frames = ((self.left, self.left_frame), (self.right, self.right_frame))
        for n in range(turns):
            at, item = self.moments(self.left)[n]
            self.pass_time(datetime.fromisoformat(at) + timedelta(seconds=30))
            self.assertEqual(self.shows(self.left, self.right), [item, item])
            for screen, frame in frames:
                frame.panel = frame.turns[n][1]
                self.assertEqual(etag_of(self.on_screen(screen)), frame.panel, (screen, at))

    def planned(self):
        return [datetime.fromisoformat(at) for at, _ in self.moments(self.left)]

    def test_both_go_on_by_themselves_at_the_same_moments(self):
        photo, *others = self.photos()
        self.together([photo, self.text("Words"), *others], [self.left, self.right], order="shuffled")
        self.visit_both(later=17)
        self.assertEqual(self.left_frame.count, 48)
        self.both_follow(9)
        self.visit_both()
        self.assertEqual((self.left_frame.repainted, self.right_frame.repainted), (False, False))

    def test_frames_that_sleep_and_check_in_differently(self):
        self.fast = True
        self.set_to(self.left, checkin_minutes=10, night={"from": "22:00", "to": "06:00"})
        self.set_to(self.right, checkin_minutes=60, quiet={"from": "05:00", "to": "07:30"})
        self.together([*self.photos(), *self.items("A", "B")], [self.left, self.right], seconds=600)
        self.visit_both(later=7)
        moments = [at.strftime("%H:%M") for at in self.planned()]
        self.assertEqual(moments[0], "08:30", "no faster than the frame that checks in least often")
        self.assertFalse([m for m in moments if m >= "22:00" or m < "07:30"], moments)
        self.assertIn("07:30", moments)
        self.both_follow(20)
        self.assertEqual(self.row(self.left)["playback"]["at_least_s"], 3600)

    def test_older_firmware_comes_just_after_the_change(self):
        photos = self.photos()
        self.together(photos, [self.left, self.right], seconds=1800)
        waits = []
        for screen in (self.left, self.right):
            waits.append(scheduler.next_change(self.settings, screen, Clock.moment)[0])
            Clock.moment += timedelta(minutes=5)
        self.assertEqual(waits[0], waits[1])
        self.assertEqual(waits[0].strftime("%H:%M"), "08:30")

    def test_a_press_moves_all_and_a_press_on_the_next_frame_follows(self):
        photos = self.photos()
        self.together(photos, [self.left, self.right])
        self.visit_both()
        self.left_frame.visit(press="right")
        self.assertEqual(self.shows(self.left, self.right), [photos[1]] * 2)
        self.assertTrue(self.left_frame.repainted)
        # The other frame still shows the photo before. Its button brings the one that is on the left.
        self.right_frame.visit(press="right")
        self.assertTrue(self.right_frame.repainted)
        self.assertEqual(self.shows(self.left, self.right), [photos[1]] * 2)
        self.assertEqual(self.right_frame.panel, etag_of(self.on_screen(self.right)))
        # Once it is there, it goes on for all, and now the left one follows.
        self.right_frame.visit(press="right")
        self.assertEqual(self.shows(self.left, self.right), [photos[2]] * 2)
        self.left_frame.visit(press="right")
        self.assertEqual(self.shows(self.left, self.right), [photos[2]] * 2)
        self.both_follow(3)

    def test_a_frame_that_came_by_itself_goes_on_with_a_press(self):
        """At its check-in, or because the same photo came by from its own list."""
        photos = self.photos()
        self.together(photos, [self.left, self.right])
        self.visit_both()
        self.left_frame.visit(press="right")
        self.right_frame.visit()
        self.right_frame.visit(press="right")
        self.assertEqual(self.shows(self.left), [photos[2]])
        self.left_frame.panel = self.left_frame.turns[0][1]
        self.assertEqual(self.left_frame.panel, etag_of(self.on_screen(self.left)))
        self.left_frame.visit(press="right")
        self.assertEqual(self.shows(self.left, self.right), [photos[0]] * 2)

    def test_what_was_just_chosen_comes_with_a_press(self):
        photos = self.photos()
        self.together(photos, [self.left, self.right])
        for frame in (self.left_frame, self.right_frame):
            frame.visit(press="right")
        self.assertEqual(self.shows(self.left, self.right), [photos[0]] * 2)
        self.control(self.left, action="jump", index=2)
        for frame in (self.right_frame, self.left_frame):
            frame.visit(press="right")
        self.assertEqual(self.shows(self.left, self.right), [photos[2]] * 2)

    def test_the_app_was_away(self):
        """One frame had all images, the other only the first two: they go on from the farthest."""
        photos = self.photos()
        self.together([*photos, *self.items("A", "B")], [self.left, self.right])
        self.left_frame.visit()
        self.right_frame.visit(most=2)
        Clock.moment += timedelta(hours=4, minutes=10)
        for frame in (self.left_frame, self.right_frame):
            frame.panel = [etag for at, etag in frame.turns if at <= Clock.moment][-1]
        self.tick()
        place = self.in_one_place(self.left, self.right)
        self.assertEqual(place["index"], 4)
        self.assertEqual(etag_of(self.on_screen(self.left)), self.left_frame.panel)
        self.visit_both()
        self.assertEqual((self.left_frame.repainted, self.right_frame.repainted), (False, True))
        self.both_follow(3)

    def test_a_rule_on_one_frame_leaves_the_other_alone(self):
        photos = self.photos()
        self.rule(self.text("News"), [self.right], at="09:40")
        self.together(photos, [self.left, self.right])
        self.visit_both()
        self.assertEqual(len(self.moments(self.right)), 2)
        self.both_follow(2)
        self.assertEqual(len(self.moments(self.left)), 48)

    def test_a_split_photo_is_not_drawn_in_16_shades(self):
        for screen in (self.left, self.right):
            self.set_to(screen, photo16=True)
        self.together(self.photos(), [self.left, self.right])
        self.left_frame.visit(photos=True, photo16=True)
        self.assertEqual({len(image) for image in self.left_frame.shelf.values()}, {30000})


class Companies(unittest.TestCase):
    def test_who_goes_along(self):
        def screen(id_, group=None, playlist="p", **more):
            mine = {"slice": {"index": 0, "count": 2, "gap_mm": 0, "group": group}} if group else {}
            return {"id": id_, "assignment": {"type": "playlist", "playlist_id": playlist, **mine}, **more}

        rows = [
            screen("a", "g"),
            screen("b", "g"),
            screen("c", "g", playlist="q"),
            screen("d"),
            screen("e", "h"),
            screen("f", "g", removing={"since": "now"}),
            {"id": "h", "assignment": {"type": "item", "item_id": "x", "rule_id": "r"}},
        ]
        away = {"h": {"assignment": rows[0]["assignment"]}}
        found = together.companies(rows, away)
        ids = {id_: [row["id"] for row in company] for id_, company in found.items()}
        everyone = ["a", "b", "h"]
        self.assertEqual(ids, {"a": everyone, "b": everyone, "h": everyone, "c": ["c"], "e": ["e"]})

    def test_hours_that_follow_each_other(self):
        at = datetime(2027, 3, 4, 23, 0)
        hours = [("22:00", "06:00"), ("05:00", "07:30"), ("12:00", "13:00")]
        self.assertEqual(scheduler._after(at, hours), datetime(2027, 3, 5, 7, 30))
        self.assertIsNone(scheduler._after(at.replace(hour=10), hours))
        scheduler._after(at, [("00:00", "12:00"), ("12:00", "00:00")])  # all day: it ends


if __name__ == "__main__":
    unittest.main()
