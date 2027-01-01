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
from test_wifi_frames import Paired  # noqa: E402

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

    def test_the_order_of_the_presses(self):
        item = self.photo()
        self.assign([KITCHEN, LIVING], type="item", item_id=item)
        start = self.listen()
        self.assertEqual(start["device_ids"], [])
        for id_ in (KITCHEN, LIVING):
            event = self.client.post(f"/api/devices/{id_}/press", json={"press": "double"}).json()
            self.assertEqual(event["action"], "pair")
        heard = self.listen(start["number"])
        self.assertEqual(heard["device_ids"], [KITCHEN, LIVING])
        self.assertEqual(self.listen(heard["number"])["device_ids"], [])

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
        self.assertEqual(self.listen(start["number"])["device_ids"], [wall])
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
            self.assertEqual(pairing.listen()["device_ids"], [])

    def test_trying_an_action_in_the_app_is_not_a_press(self):
        start = self.listen()
        body = {"press": "single", "try_action": {"action": "none"}}
        event = self.client.post(f"/api/devices/{LIVING}/press", json=body).json()
        self.assertEqual(event["action"], "none")
        self.assertEqual(self.listen(start["number"])["device_ids"], [])
        self.assertEqual(self.client.post("/api/groups/pairing", json={"after": "x"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
