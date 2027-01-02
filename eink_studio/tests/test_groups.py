"""Screens that hang side by side as one: making a group, its order, and the photo over it."""

import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio import groups  # noqa: E402
from eink_studio.panels import PANELS, gap_pixels  # noqa: E402
from test_wifi_frames import Frame, Paired  # noqa: E402

LIVING, KITCHEN, BEDROOM, OFFICE = "simulator", "simulator-white", "simulator-blue", "simulator-red"


def _slope() -> bytes:
    """A wide photo with one straight line, a little lower on the left than on the right."""
    image = Image.new("RGB", (2400, 900), "white")
    ImageDraw.Draw(image).line((0, 550, 2400, 350), fill="black", width=24)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class Grouped(Paired):
    def make(self, *ids, name="Above the sofa", gap=0, status=201):
        body = {"name": name, "device_ids": list(ids), "gap_mm": gap}
        reply = self.client.post("/api/groups", json=body)
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def change(self, group, status=200, **values):
        reply = self.client.patch(f"/api/groups/{group['id']}", json=values)
        self.assertEqual(reply.status_code, status, reply.text)
        return reply.json()

    def photo(self, data=None):
        reply = self.client.post(
            "/api/designs", data={"name": "Line"}, files={"file": ("p.png", data or _slope(), "image/png")}
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["id"]

    def assign(self, ids, **assignment):
        reply = self.client.post("/api/devices/assign", json={"device_ids": ids, "assignment": assignment})
        self.assertEqual(reply.status_code, 200, reply.text)

    def over(self, ids, item):
        self.assign(ids, type="item", item_id=item, slice={"count": len(ids)})

    def part_of(self, device_id):
        mine = (self.device(device_id)["assignment"] or {}).get("slice")
        return mine and (mine["index"], mine["count"])

    def picture(self, path):
        reply = self.client.get(path)
        self.assertEqual(reply.status_code, 200, reply.text)
        return Image.open(io.BytesIO(reply.content)).convert("RGB")

    def on(self, device_id):
        return self.picture(f"/api/devices/{device_id}/preview").tobytes()


class GroupTests(Grouped, unittest.TestCase):
    def test_a_group_has_an_order_of_its_own_and_hangs_together_in_the_list(self):
        group = self.make(OFFICE, LIVING, gap=25)
        self.assertEqual(self.client.get("/api/groups").json(), [group])
        rows = self.client.get("/api/devices").json()
        self.assertEqual([d["id"] for d in rows], [OFFICE, LIVING, KITCHEN, BEDROOM])
        mine = {"index": 1, "count": 2, "gap_mm": 25, "group": group["id"], "name": "Above the sofa"}
        self.assertEqual(rows[1]["group"], mine)
        self.assertIsNone(rows[2]["group"])
        # Also when the list is put in another order.
        order = [KITCHEN, LIVING, BEDROOM, OFFICE]
        rows = self.client.put("/api/devices/order", json=order).json()
        self.assertEqual([d["id"] for d in rows], [KITCHEN, OFFICE, LIVING, BEDROOM])
        self.assertEqual(rows[2]["group"], mine)

    def test_what_cannot_be_a_group(self):
        self.make(LIVING, KITCHEN)
        for ids in ([BEDROOM], [BEDROOM, BEDROOM], [BEDROOM, "gone"], "simulator", [BEDROOM, 3]):
            with self.subTest(ids=ids):
                body = {"name": "x", "device_ids": ids}
                self.assertEqual(self.client.post("/api/groups", json=body).status_code, 422)
        taken = self.make(KITCHEN, OFFICE, status=422)
        self.assertEqual(taken["detail"], "Kitchen is already in the group Above the sofa")
        for wrong in ({"gap": -1}, {"gap": 201}, {"gap": 2.5}, {"gap": True}, {"name": " "}):
            with self.subTest(**wrong):
                self.make(BEDROOM, OFFICE, status=422, **wrong)
        self.assertEqual(len(self.client.get("/api/groups").json()), 1)
        gone = {"id": "nothing"}
        self.change(gone, status=404, name="x")
        self.assertEqual(self.client.delete("/api/groups/nothing").status_code, 404)

    def test_a_photo_goes_over_the_group_in_its_own_order(self):
        self.make(OFFICE, LIVING)
        item = self.photo()
        self.over([LIVING, OFFICE], item)  # however the screens are named
        self.assertEqual([self.part_of(OFFICE), self.part_of(LIVING)], [(0, 2), (1, 2)])
        for index, id_ in enumerate((OFFICE, LIVING)):
            part = self.picture(f"/api/designs/{item}/preview-slice?index={index}&count=2")
            self.assertEqual(self.on(id_), part.tobytes())

    def test_another_order_or_space_reaches_the_screens(self):
        group, item = self.make(LIVING, KITCHEN), self.photo()
        self.over([LIVING, KITCHEN], item)
        left, right = self.on(LIVING), self.on(KITCHEN)
        self.change(group, device_ids=[KITCHEN, LIVING])
        self.assertEqual((self.on(KITCHEN), self.on(LIVING)), (left, right))
        self.change(group, gap_mm=40)
        part = self.picture(f"/api/designs/{item}/preview-slice?index=0&count=2&gap=40")
        self.assertEqual(self.on(KITCHEN), part.tobytes())
        self.assertNotEqual(self.on(KITCHEN), left)

    def test_only_a_new_name_draws_nothing_again(self):
        group = self.make(LIVING, KITCHEN)
        self.over([LIVING, KITCHEN], self.photo())
        before = self.device(LIVING)["updated_at"]
        self.change(group, name="Hallway")
        self.client.get("/api/devices")
        self.assertEqual(self.device(LIVING)["updated_at"], before)
        self.assertEqual(self.device(LIVING)["group"]["name"], "Hallway")

    def test_a_screen_joins_and_leaves_the_picture(self):
        group, item = self.make(LIVING, KITCHEN), self.photo()
        self.over([LIVING, KITCHEN], item)
        self.change(group, device_ids=[BEDROOM, LIVING, KITCHEN])
        self.assertEqual([self.part_of(id_) for id_ in (BEDROOM, LIVING, KITCHEN)], [(0, 3), (1, 3), (2, 3)])
        self.change(group, device_ids=[LIVING, KITCHEN])
        self.assertEqual([self.part_of(id_) for id_ in (BEDROOM, LIVING, KITCHEN)], [None, (0, 2), (1, 2)])
        whole = self.picture(f"/api/designs/{item}/preview").tobytes()
        self.assertEqual(self.on(BEDROOM), whole)
        self.assertEqual(self.client.delete(f"/api/groups/{group['id']}").status_code, 204)
        self.assertEqual((self.on(LIVING), self.on(KITCHEN)), (whole, whole))

    def test_a_screen_with_something_of_its_own_keeps_it(self):
        group, item, own = self.make(LIVING, KITCHEN, BEDROOM), self.photo(), self.item("red")
        self.over([LIVING, KITCHEN, BEDROOM], item)
        self.assign([KITCHEN], type="item", item_id=own)
        self.change(group, gap_mm=10)
        self.assertEqual(self.device(KITCHEN)["current_item"]["id"], own)
        self.assertEqual([self.part_of(LIVING), self.part_of(BEDROOM)], [(0, 3), (2, 3)])

    def test_something_for_a_while_goes_back_to_the_new_part(self):
        group, item, brief = self.make(LIVING, KITCHEN), self.photo(), self.item("red")
        self.over([LIVING, KITCHEN], item)
        right = self.on(KITCHEN)
        for_an_hour = {"action": "temporary", "item_id": brief, "duration": "hour"}
        self.client.post(f"/api/devices/{LIVING}/playback", json=for_an_hour)
        self.change(group, device_ids=[KITCHEN, LIVING])
        self.assertEqual(self.device(LIVING)["current_item"]["id"], brief)
        self.client.post(f"/api/devices/{LIVING}/playback", json={"action": "return"})
        self.assertEqual(self.part_of(LIVING), (1, 2))
        self.assertEqual(self.on(LIVING), right)

    def test_removing_a_screen_leaves_the_others_together(self):
        self.make(LIVING, KITCHEN, BEDROOM)
        item = self.photo()
        self.over([LIVING, KITCHEN, BEDROOM], item)
        self.assertEqual(self.client.delete(f"/api/devices/{KITCHEN}").status_code, 204)
        self.assertEqual([self.part_of(LIVING), self.part_of(BEDROOM)], [(0, 2), (1, 2)])
        self.client.delete(f"/api/devices/{BEDROOM}")
        self.assertEqual(self.client.get("/api/groups").json(), [])
        self.assertIsNone(self.part_of(LIVING))

    def test_a_removal_that_is_cancelled_gives_the_part_back(self):
        self.make(LIVING, KITCHEN)
        self.over([LIVING, KITCHEN], self.photo())
        before = self.on(KITCHEN)
        self.client.delete(f"/api/devices/{KITCHEN}?clear=true")
        reply = self.client.post(f"/api/devices/{KITCHEN}/cancel-removal")
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual((self.part_of(KITCHEN), self.on(KITCHEN)), ((1, 2), before))


class SpaceTests(Grouped, unittest.TestCase):
    """What falls between two frames is left out, so a straight line stays straight."""

    def test_millimetres_in_pixels(self):
        # The picture of a 4.2 inch panel is about 85 mm wide.
        self.assertEqual(gap_pixels(PANELS["picpak_42"], 0), 0)
        self.assertAlmostEqual(gap_pixels(PANELS["picpak_42"], 85), 400, delta=3)
        self.assertAlmostEqual(gap_pixels(PANELS["spectra6_133"], 270), 1600, delta=6)

    def test_a_line_runs_on_from_frame_to_frame(self):
        item, gap = self.photo(), 60
        space = gap_pixels(PANELS["picpak_42"], gap)

        def line(part, column):
            dark = [y for y in range(part.height) if sum(part.getpixel((column, y))) < 250]
            return sum(dark) / len(dark)

        for count in (2, 3):
            address = f"/api/designs/{item}/preview-slice?count={count}&gap={gap}&index="
            first, second = self.picture(address + "0"), self.picture(address + "1")
            self.assertEqual(first.size, (400, 300))
            slope = (line(first, 380) - line(first, 20)) / 360
            there = line(first, 380) + slope * (20 + space + 20)  # across the space, to column 20 of the next
            self.assertAlmostEqual(line(second, 20), there, delta=3)

    def test_the_preview_of_all_of_them_leaves_the_space_open(self):
        item, space = self.photo(), gap_pixels(PANELS["picpak_42"], 30)
        reply = self.client.get(f"/api/designs/{item}/preview?shape=landscape-2&gap=30")
        together = Image.open(io.BytesIO(reply.content))
        self.assertEqual(together.size, (800 + space, 300))
        self.assertEqual(together.getpixel((400 + space // 2, 150))[3], 0)
        second = self.picture(f"/api/designs/{item}/preview-slice?index=1&count=2&gap=30")
        box = (400 + space, 0, 800 + space, 300)
        self.assertEqual(together.crop(box).convert("RGB").tobytes(), second.tobytes())
        self.assertEqual(self.client.get(f"/api/designs/{item}/preview?gap=900").status_code, 422)


class PairingTests(Grouped, unittest.TestCase):
    """Pressing the buttons from left to right says which frames belong together."""

    def listen(self, after=None):
        reply = self.client.post("/api/groups/pairing", json={"after": after})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def pressed(self, after):
        heard = self.listen(after)["heard"]
        self.assertEqual({event["kind"] for event in heard} - {"press"}, set())
        return [event["device_ids"][0] for event in heard]

    def test_the_order_of_the_presses(self):
        item = self.photo()
        self.assign([KITCHEN, LIVING], type="item", item_id=item)
        start = self.listen()
        self.assertEqual(start["heard"], [])
        for id_ in (KITCHEN, LIVING):
            event = self.client.post(f"/api/devices/{id_}/press", json={"press": "double"}).json()
            self.assertEqual(event["action"], "pair")
        self.assertEqual(self.pressed(start["number"]), [KITCHEN, LIVING])
        self.assertEqual(self.pressed(self.listen(start["number"])["number"]), [])

    def test_a_real_frame_presses_and_shows_what_it_showed(self):
        wall, one, two = self.add(), self.item("red"), self.item("yellow")
        playlist = self.client.post(
            "/api/playlists", json={"name": "P", "design_ids": [one, two], "interval_seconds": 3600}
        ).json()
        self.assign([wall], type="playlist", playlist_id=playlist["id"])
        self.frame.wake()
        start, shown = self.listen(), self.frame.panel
        self.frame.tap("right")
        self.frame.wake(lost_answer=True)  # it tells of the same press twice
        self.assertEqual(self.pressed(start["number"]), [wall])
        self.assertEqual((self.device(wall)["current_item"]["id"], self.frame.panel), (one, shown))
        # Done: the button goes on with the playlist again.
        self.assertEqual(self.client.delete("/api/groups/pairing").status_code, 204)
        self.frame.tap("right")
        self.frame.wake()
        self.assertEqual(self.device(wall)["current_item"]["id"], two)

    def test_a_page_that_is_gone_gives_the_buttons_back(self):
        with patch.object(groups.time, "monotonic", return_value=1000.0) as clock:
            pairing = groups.Pairing()
            self.assertFalse(pairing.takes(LIVING))
            pairing.listen()
            clock.return_value += pairing.KEEP - 1
            self.assertTrue(pairing.takes(LIVING))
            clock.return_value += 2
            self.assertFalse(pairing.takes(KITCHEN))
            self.assertEqual(pairing.listen()["heard"], [])

    def test_trying_an_action_in_the_app_is_not_a_press(self):
        start = self.listen()
        body = {"press": "single", "try_action": {"action": "none"}}
        event = self.client.post(f"/api/devices/{LIVING}/press", json=body).json()
        self.assertEqual(event["action"], "none")
        self.assertEqual(self.pressed(start["number"]), [])
        self.assertEqual(self.client.post("/api/groups/pairing", json={"after": "x"}).status_code, 422)


class TapTests(Grouped, unittest.TestCase):
    """Two frames that are tapped against each other feel it at the same moment, and tell that later."""

    OTHER = "02:00:00:00:44:AF"

    def setUp(self):
        super().setUp()
        clock = patch.object(groups.time, "monotonic", side_effect=lambda: self.now)
        self.now = 1000.0
        clock.start()
        self.addCleanup(clock.stop)
        self.wall = self.add()
        self.frame.wake()
        self.second = Frame(self.lan, self.OTHER)
        self.hall = self.add_frame(self.second, "Hall")
        for frame in (self.frame, self.second):
            frame.more = {"knock": True}
            frame.wake()

    def add_frame(self, frame, name):
        frame.wake()
        body = {"kind": "wifi", "discovery_token": "wifi:" + frame.mac, "name": name}
        reply = self.client.post("/api/devices", json=body)
        self.assertEqual(reply.status_code, 201, reply.text)
        frame.wake()
        return reply.json()["id"]

    def open(self):
        self.number = self.client.post("/api/groups/pairing", json={"after": None}).json()["number"]

    def heard(self):
        reply = self.client.post("/api/groups/pairing", json={"after": self.number}).json()
        self.number = reply["number"]
        return [(event["kind"], *event["device_ids"]) for event in reply["heard"]]

    def tell(self, frame, at, mg=2400, **how):
        """This frame tells now that it felt a knock at that moment."""
        frame.knock = (round((self.now - at) * 1000), mg)
        frame.wake(**how)

    def test_two_that_felt_the_same_knock_belong_together(self):
        self.open()
        self.now = 1012.0
        with self.assertLogs("eink_studio.frame_server", "INFO") as log:
            self.tell(self.frame, 1008.3)
        self.assertIn("Wall felt a knock 3700 ms ago, of 2400 mg", log.output[0])
        self.assertIs(self.frame.answer["grouping"], True)  # so it may do so again
        self.assertEqual(self.heard(), [("knock", self.wall)])
        # The other had to look for its network first. What counts is when it was, not when it is told.
        self.now = 1031.0
        self.tell(self.second, 1008.9)
        self.assertEqual(self.heard(), [("tap", self.wall, self.hall)])
        self.assertEqual(self.heard(), [])
        # Which one hangs on the left is said with the button, as before.
        self.second.tap("right")
        self.second.wake()
        self.assertEqual(self.heard(), [("press", self.hall)])
        self.make(self.hall, self.wall)

    def test_at_another_moment_it_is_something_else(self):
        self.open()
        self.now = 1012.0
        self.tell(self.frame, 1011)  # they arrive together, and one of them was put on the table before
        self.tell(self.second, 1006)
        self.assertEqual(self.heard(), [("knock", self.wall), ("knock", self.hall)])
        # Another try, and nothing stays behind of the first.
        self.now = 1030.0
        self.tell(self.second, 1027)
        self.tell(self.frame, 1027.4)
        self.assertEqual(self.heard(), [("knock", self.hall), ("tap", self.hall, self.wall)])

    def test_a_knock_told_twice_is_one(self):
        self.open()
        self.now = 1010.0
        self.tell(self.frame, 1008, lost_answer=True)
        self.tell(self.second, 1008, lost_answer=True)
        self.assertEqual(self.heard(), [("knock", self.wall), ("tap", self.wall, self.hall)])

    def test_of_three_the_two_that_are_nearest(self):
        third = Frame(self.lan, "02:00:00:00:55:B0")
        attic = self.add_frame(third, "Attic")
        self.open()
        self.now = 1010.0
        self.tell(third, 1006.2)
        self.tell(self.frame, 1008.0)
        self.assertEqual(self.heard(), [("knock", attic), ("tap", attic, self.wall)])
        self.now = 1020.0
        self.tell(third, 1016.6)
        self.tell(self.frame, 1018.7)
        self.tell(self.second, 1018.5)
        self.assertEqual(self.heard()[-1], ("tap", self.wall, self.hall))

    def test_without_the_window_a_knock_does_nothing(self):
        item = self.item("red")
        self.assign([self.wall], type="item", item_id=item)
        self.tell(self.frame, self.now - 1)
        self.tell(self.second, self.now - 1)
        self.assertNotIn("grouping", self.frame.answer)
        self.assertEqual(self.device(self.wall)["current_item"]["id"], item)
        self.assertEqual(self.client.get(f"/api/devices/{self.wall}/activity").json()[0]["kind"], "checkin")
        self.open()  # and it does not count afterwards either
        self.assertEqual(self.heard(), [])

    def test_a_frame_only_listens_when_there_is_another_one(self):
        self.assertIs(self.frame.answer["config"]["knock"], True)
        self.assertTrue(self.device(self.wall)["feels_knocks"])
        self.client.delete(f"/api/devices/{self.hall}?clear=false")
        self.frame.wake()
        self.assertIs(self.frame.answer["config"]["knock"], False)

    def test_older_firmware_keeps_its_button(self):
        self.frame.more = {}
        self.frame.wake()
        self.assertFalse(self.device(self.wall)["feels_knocks"])
        self.open()
        self.frame.tap("right")
        self.frame.wake()
        self.assertEqual(self.heard(), [("press", self.wall)])

    def test_nonsense_is_no_knock(self):
        self.open()
        for ago, mg in (("x", 1), (-5, 1), (10**9, 1), ("", 1)):
            self.frame.knock = (ago, mg)
            self.frame.wake()
        path = f"/api/v1/device/{self.frame.id}/status"
        for ago in (True, "12", 1.5, None, -1):
            self.lan.post(path, json={"knock_ms": ago, "knock_mg": []}, headers=self.frame.auth())
        self.assertEqual(self.heard(), [])

    def test_how_hard_it_was_is_kept_with_the_measurements(self):
        self.frame.more = {"knock": True, "jolt_mg": 612}
        with self.assertLogs(
            "eink_studio.frame_server", "INFO"
        ) as log:  # for whoever tries it with real frames
            self.frame.wake()
        self.assertIn("the strongest jolt was 612 mg", "".join(log.output))
        self.frame.more = {"knock": True}
        self.frame.wake()
        kept = self.client.get(f"/api/devices/{self.wall}/battery").json()
        self.assertEqual([row.get("jolt") for row in kept[-2:]], [612, None])


if __name__ == "__main__":
    unittest.main()
