"""Adding a new frame with the button of one that is in the app: the question, the answer, and what stays as it was."""

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import ImageChops

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).resolve().parent)]

from eink_studio import add_by_button, wifi_frames  # noqa: E402
from eink_studio.devices import get_device, update_device  # noqa: E402
from eink_studio.on_panel import etag_of  # noqa: E402
from eink_studio.panels import PANELS, render_for  # noqa: E402
from eink_studio.render import upside_down  # noqa: E402
from eink_studio.render.add_frame import add_frame_image  # noqa: E402
from test_bluetooth_visits import BluetoothFrame, carrier  # noqa: E402
from test_wifi_frames import MAC, Frame, Paired  # noqa: E402

NEW, OTHER = "02:00:00:00:41:0B", "02:00:00:00:41:0C"
RED, BLACK = bytes([0xFF]) * 30000, bytes(30000)


class NewFrame(Frame):
    """A frame with our firmware that has Wi-Fi, and is not in the app."""

    def __init__(self, http, mac=NEW, serial="D6AB12R"):
        super().__init__(http, mac)
        self.id, self.serial = "picpak-" + mac.replace(":", "").lower()[-6:], serial

    def pair(self):
        body = {"device_id": self.id, "mac": self.mac, "kind": "picpak_studio", "fw_version": "0.1.17"}
        reply = self.http.post("/api/v1/device/discover", json={**body, "serial": self.serial}).json()
        if reply["registered"]:
            self.id, self.token = reply["device_id"], reply["device_token"]
        else:
            self.sleep = reply["retry_after_s"]
        return reply["registered"]


def question(mac=NEW, **look):
    image = add_frame_image(add_by_button.name_on_screen(mac), 2, **look)
    return render_for(PANELS["picpak_42"], image, photo=False, portrait=look.get("portrait", False)).frame


class Asked(Paired):
    """One frame on the wall goes through a playlist of red and black; its button brings the next one."""

    def setUp(self):
        super().setUp()
        self.clock = SimpleNamespace(now=1000.0)
        self.clock.monotonic = lambda: self.clock.now
        for module in (add_by_button, wifi_frames):
            change = patch.object(module, "time", self.clock)
            change.start()
            self.addCleanup(change.stop)
        self.client.put("/api/settings/app-address", json={"url": "http://192.168.1.20:8765/"})
        self.wall = self.add()
        body = {"name": "P", "design_ids": [self.item("red"), self.item("black")], "interval_seconds": 86400}
        self.playlist = self.client.post("/api/playlists", json=body).json()["id"]
        self.play(self.wall)
        self.frame.wake()
        self.assertEqual(self.frame.panel, RED)
        self.new = NewFrame(self.lan)

    def play(self, *ids):
        assignment = {"type": "playlist", "playlist_id": self.playlist}
        reply = self.client.post(
            "/api/devices/assign", json={"device_ids": list(ids), "assignment": assignment}
        )
        self.assertEqual(reply.status_code, 200, reply.text)

    def button(self, device_id, **actions):
        values = self.device(device_id)["settings"]
        values["button"] |= {press: {"action": action} for press, action in actions.items()}
        reply = self.client.put(f"/api/devices/{device_id}/settings", json=values)
        self.assertEqual(reply.status_code, 200, reply.text)

    def press(self, button="right", frame=None, **how):
        (frame or self.frame).tap(button)
        return (frame or self.frame).wake(**how)

    def ids(self):
        return {d["id"] for d in self.client.get("/api/devices").json()}

    def added(self, mac=NEW):
        rows = self.client.get("/api/devices").json()
        return next((d for d in rows if (d.get("wifi") or {}).get("mac") == mac), None)

    def presses(self, device_id=None):
        rows = self.client.get(f"/api/devices/{device_id or self.wall}/activity").json()
        return [row["action"] for row in reversed(rows) if row["kind"] == "press"]


class AddByButtonTests(Asked, unittest.TestCase):
    def test_a_press_asks_and_a_second_one_adds(self):
        self.assertEqual(self.new.wake(), "waiting")
        self.assertEqual(self.press(), 200)
        self.assertEqual(self.frame.panel, question())
        self.assertEqual(self.frame.sleep, add_by_button.STAYS_FOR)
        self.assertIsNone(self.added())
        self.assertEqual(self.press(), 200)
        # The own image is back: not the next one, because both presses were for the new frame.
        self.assertEqual(self.frame.panel, RED)
        self.assertGreater(self.frame.sleep, 600)
        self.assertEqual(self.presses(), ["ask_to_add", "add_frame"])
        screen = self.added()
        self.assertEqual((screen["name"], screen["case_color"]), ("picpak-red-41:0B", "red"))
        self.assertEqual((screen["added_with"], screen["settings"]["connection"]), (self.wall, "ble_wifi"))
        # Its next call brings a key and its first image, the code that leads to its content.
        self.assertEqual(self.new.sleep, wifi_frames.SOON)
        self.assertEqual(self.new.wake(), 200)
        start = self.client.get(f"/api/devices/{screen['id']}/frame").content
        self.assertEqual(self.new.panel, start)
        # And the button goes on with the playlist.
        self.press()
        self.assertEqual(self.frame.panel, BLACK)

    def test_doing_nothing_changes_nothing(self):
        self.new.wake()
        before = self.ids()
        self.press()
        self.clock.now += 140
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual((self.frame.panel, self.ids()), (RED, before))
        self.assertGreater(self.frame.sleep, 600)
        # It asked once. From now on the button does its own work, also while the new frame still waits.
        self.new.wake()
        self.press()
        self.assertEqual(self.frame.panel, BLACK)
        self.assertEqual(self.presses(), ["ask_to_add", "next_item"])

    def test_a_knock_is_no_answer(self):
        """From firmware 0.1.18 a frame that is bumped tells that. Whoever reaches for its button may bump it."""
        self.new.wake()
        self.press()
        self.clock.now += 20
        self.frame.knock = (900, 1800)
        self.assertEqual(self.frame.wake(), 304)
        self.assertEqual((self.frame.panel, self.added()), (question(), None))
        self.assertEqual(self.frame.sleep, add_by_button.STAYS_FOR)
        self.press()
        self.assertEqual(self.frame.panel, RED)
        self.assertIsNotNone(self.added())
        self.assertEqual(self.presses(), ["ask_to_add", "add_frame"])

    def test_another_gesture_is_a_no_and_nothing_else(self):
        for number, button in enumerate(("double", "refresh")):
            with self.subTest(button=button):
                new = NewFrame(self.lan, mac=f"02:00:00:00:42:0{number}")
                new.wake()
                self.press()
                self.assertEqual(self.frame.panel, question(new.mac))
                with patch.object(self.frame, "tap", self.frame.tap):
                    self.frame.tap(button if button == "double" else "refresh")
                    self.wake_with_name()
                self.assertEqual(self.frame.panel, RED)
                self.assertIsNone(self.added(new.mac))
                self.assertEqual(self.presses()[-1], "not_added")
        self.assertFalse(get_device(self.settings, self.wall).get("status_asked"))

    def wake_with_name(self):
        """Our own firmware also names its image when the button was held, unlike the one that Frame follows."""
        name, number = self.frame.press
        self.frame.press = None
        headers = {**self.frame.auth(), "If-None-Match": self.frame.etag}
        query = {"button": name, "button_event_id": number}
        address = f"/api/v1/device/{self.frame.id}/frame"
        reply = self.lan.get(address, params=query, headers=headers)
        self.frame.panel = self.lan.get(reply.json()["url"]).content
        self.frame.etag = reply.headers["ETag"]

    def test_a_question_that_never_got_there_is_not_answered(self):
        self.new.wake()
        # The frame hears that there is a new image, but its download fails: it still shows the red one.
        query = {"button": "right", "button_event_id": 900}
        address, headers = f"/api/v1/device/{self.frame.id}/frame", self.frame.auth()
        headers["If-None-Match"] = self.frame.etag
        self.assertEqual(self.lan.get(address, params=query, headers=headers).status_code, 200)
        self.press()  # once more, because nothing happened
        self.assertEqual(self.frame.panel, question())
        self.assertIsNone(self.added())
        self.press()
        self.assertIsNotNone(self.added())

    def test_one_press_that_is_told_twice_is_one_press(self):
        self.new.wake()
        self.press(lost_answer=True)
        self.assertEqual(self.frame.panel, question())
        self.assertIsNone(self.added())
        self.assertEqual(self.presses(), ["ask_to_add"])

    def test_a_press_that_only_comes_with_the_report_does_its_own_work(self):
        """The image was asked for before it, so a question could not get there any more."""
        self.new.wake()
        body = {"button": "right", "button_event_id": 77, "etag": self.frame.etag}
        self.lan.post(f"/api/v1/device/{self.frame.id}/status", json=body, headers=self.frame.auth())
        self.assertEqual(self.presses(), ["next_item"])

    def test_an_answer_that_comes_too_late_is_a_no(self):
        self.new.wake()
        self.press()
        self.clock.now += add_by_button.ANSWER_WITHIN + 1
        self.press()
        self.assertEqual((self.frame.panel, self.added()), (RED, None))
        self.assertEqual(self.presses(), ["ask_to_add", "not_added"])

    def test_somebody_else_was_first(self):
        self.new.wake()
        self.press()
        body = {"kind": "wifi", "discovery_token": "wifi:" + NEW, "name": "Hall"}
        self.assertEqual(self.client.post("/api/devices", json=body).status_code, 201)
        count = len(self.ids())
        self.press()
        self.assertEqual((self.frame.panel, len(self.ids())), (RED, count))
        self.assertIsNone(self.added().get("added_with"))

    def test_only_in_the_first_minutes_or_after_a_press_on_the_new_one(self):
        self.new.wake()
        for _ in range(15):
            self.clock.now += 60
            self.new.wake()
        self.assertEqual(self.new.sleep, wifi_frames.SELDOM)
        self.assertFalse(self.client.get("/api/devices/discovered").json()[0]["by_button"])
        self.press()
        self.assertEqual((self.frame.panel, self.presses()), (BLACK, ["next_item"]))
        # It calls when it was told to: still nothing new. Long before that: someone pressed its button.
        self.clock.now += wifi_frames.SELDOM - 20
        self.new.wake()
        self.press()
        self.assertEqual(self.presses(), ["next_item"] * 2)
        self.clock.now += 100
        self.new.wake()
        self.assertEqual(self.new.sleep, wifi_frames.SOON)
        self.assertTrue(self.client.get("/api/devices/discovered").json()[0]["by_button"])
        self.press()
        self.assertEqual(self.frame.panel, question())

    def test_two_new_frames_get_a_question_each(self):
        self.new.wake()
        self.clock.now += 30
        second = NewFrame(self.lan, OTHER, serial="D6AB12W")
        second.wake()
        self.press()  # about the one that came last, and it says that there is another
        self.assertEqual(self.frame.panel, question(OTHER, more=True))
        self.clock.now += 140
        self.frame.wake()
        self.press()
        self.assertEqual(self.frame.panel, question(NEW))
        self.press()
        self.assertEqual((self.added(OTHER), self.added(NEW)["name"]), (None, "picpak-red-41:0B"))
        self.press()
        self.assertEqual(self.presses()[-1], "next_item")

    def test_both_new_frames_can_be_added_one_after_the_other(self):
        for mac in (NEW, OTHER):
            NewFrame(self.lan, mac).wake()
            self.clock.now += 1
        for _ in range(4):
            self.press()
        self.assertTrue(self.added(NEW) and self.added(OTHER))
        self.assertEqual(self.presses(), ["ask_to_add", "add_frame"] * 2)

    def test_two_frames_ask_about_the_same_one(self):
        side = NewFrame(self.lan, OTHER)
        side.wake()
        self.press()
        self.press()
        side.wake()
        self.new.wake()
        self.press()
        self.press(frame=side)
        self.assertEqual((self.frame.panel, side.panel), (question(), question()))
        self.press(frame=side)
        self.press()
        rows = [d for d in self.client.get("/api/devices").json() if (d.get("wifi") or {}).get("mac") == NEW]
        self.assertEqual([d["added_with"] for d in rows], [self.added(OTHER)["id"]])
        self.assertEqual(self.presses()[-1], "not_added")

    def test_who_does_not_ask(self):
        self.new.wake()
        for action in add_by_button.AT_HOME:
            update_device(self.settings, self.wall, {"settings": self.with_button(action)})
            self.assertFalse(add_by_button.may_ask(self.settings, get_device(self.settings, self.wall)))
        self.assertFalse(self.client.get("/api/devices/discovered").json()[0]["by_button"])
        update_device(self.settings, self.wall, {"settings": self.with_button("next_item")})
        locked = {**self.device(self.wall)["settings"], "child_lock": True}
        self.assertEqual(self.client.put(f"/api/devices/{self.wall}/settings", json=locked).status_code, 200)
        self.press()
        self.assertEqual(self.presses(), ["next_item"])
        self.assertFalse(add_by_button.may_ask(self.settings, get_device(self.settings, "simulator")))

    def test_a_frame_without_an_image_of_its_own_does_not_ask(self):
        """Nothing would take the place of the question."""
        side = NewFrame(self.lan, OTHER)
        side.wake()
        for _ in range(2):
            self.press()
        address = self.settings.data_dir / "app-address.json"
        kept = address.read_bytes()
        address.unlink()
        self.assertEqual(side.wake(), 204)
        self.new.wake()
        self.press(frame=side)
        self.assertIsNone(side.panel)
        address.write_bytes(kept)
        self.press(frame=side)
        self.assertEqual(side.panel, question())

    def with_button(self, action):
        values = get_device(self.settings, self.wall)["settings"]
        return {**values, "button": {**values["button"], "single": {"action": action}}}

    def test_only_a_press_on_the_frame_itself_counts(self):
        self.new.wake()
        for _ in range(2):
            self.client.post(f"/api/devices/{self.wall}/press", json={"press": "single"})
        self.assertIsNone(self.added())
        self.press()
        self.client.post(f"/api/devices/{self.wall}/press", json={"press": "single"})
        self.assertIsNone(self.added())

    def test_a_group_that_is_being_made_goes_first(self):
        self.new.wake()
        self.press()
        self.assertEqual(self.frame.panel, question())
        start = self.client.post("/api/groups/pairing", json={"after": None}).json()
        self.press()
        heard = self.client.post("/api/groups/pairing", json={"after": start["number"]}).json()
        self.assertEqual(heard["heard"], [{"kind": "press", "device_ids": [self.wall]}])
        self.assertEqual((self.frame.panel, self.added()), (RED, None))

    def test_not_while_new_firmware_goes_to_the_frame(self):
        self.new.wake()
        with patch("eink_studio.frame_updates.Updates.starts_now", return_value=True):
            self.press()
        self.assertEqual(self.presses(), ["next_item"])

    def test_a_stranger_with_the_address_of_a_frame_in_the_app(self):
        """It asks for a key that only someone in the app can give again."""
        stranger = Frame(self.lan)
        self.assertEqual(stranger.wake(), "waiting")
        self.press()
        self.assertEqual(self.presses(), ["next_item"])

    def test_a_frame_that_goes_on_by_itself_waits_for_the_answer(self):
        """Its next turn would otherwise take the place of the question."""
        address = f"/api/v1/device/{self.frame.id}/frame"
        headers = {**self.frame.auth(), "If-None-Match": self.frame.etag}
        self.assertIn("X-Ahead", self.lan.get(address, params={"ahead": 1}, headers=headers).headers)
        self.new.wake()
        query = {"ahead": 1, "button": "right", "button_event_id": 5}
        reply = self.lan.get(address, params=query, headers=headers)
        self.assertNotIn("X-Ahead", reply.headers)
        self.assertEqual(self.lan.get(reply.json()["url"]).content, question())

    def test_a_group_stays_where_it_is_in_its_playlist(self):
        """A frame that still has to follow the others of its group does so after the question, not because of it."""
        side = NewFrame(self.lan, OTHER)
        side.wake()
        self.press()
        self.press()
        side.wake()
        other = self.added(OTHER)["id"]
        body = {"name": "Two", "device_ids": [self.wall, other], "gap_mm": 0}
        self.assertEqual(self.client.post("/api/groups", json=body).status_code, 201)
        update_device(self.settings, self.wall, {"follows": "2027-01-01T10:00:00+00:00"})
        self.new.wake()
        self.press()
        self.press()
        self.assertIsNotNone(self.added())
        self.assertEqual(self.presses()[-1], "add_frame")
        self.assertIsNone(self.added(OTHER)["added_with"])  # grouped, so there is nothing left to offer

    def test_the_question_is_upright_however_the_frame_hangs(self):
        values = self.device(self.wall)["settings"]
        both = {**values, "rotate_180": True, "orientation": "portrait"}
        self.assertEqual(self.client.put(f"/api/devices/{self.wall}/settings", json=both).status_code, 200)
        self.frame.wake()
        update_device(self.settings, self.wall, {"double_press": True})
        self.new.wake()
        self.press()
        self.assertEqual(self.frame.panel, upside_down(question(twice=True, portrait=True)))

    def test_without_a_colour_it_is_not_remembered_as_black(self):
        NewFrame(self.lan, serial="").wake()
        self.press()
        self.press()
        self.assertEqual(self.added()["name"], "picpak-41:0B")
        kept = self.settings.data_dir / "frame-colours.json"
        self.assertNotIn(NEW, kept.read_text() if kept.is_file() else "")

    def test_over_bluetooth(self):
        """The frame tells what is on its panel there too, and the home carries it."""
        radio = BluetoothFrame(self.frame.token)
        radio.report["etag"] = self.frame.etag

        def press(number):
            radio.report |= {"button": "right", "button_event_id": number}
            visit()

        def visit():
            info = SimpleNamespace(address=MAC, device=object(), rssi=-70)
            with (
                patch.object(carrier, "BleakClient", radio),
                patch.object(carrier.asyncio, "sleep", AsyncMock()),
            ):
                self.assertTrue(asyncio.run(carrier.visit(self, info)))

        self.new.wake()
        press(11)
        self.assertEqual(radio.panel, question())
        self.assertEqual(radio.answer["next_poll_s"], add_by_button.STAYS_FOR)
        self.assertIsNone(self.added())
        bumped = radio.report = {"etag": etag_of(question()), "knock_ms": 900, "knock_mg": 1800}
        visit()
        self.assertEqual(radio.panel, question(), "a knock is no answer")
        del bumped["knock_ms"], bumped["knock_mg"]
        press(12)
        self.assertEqual(radio.panel, RED)
        self.assertIsNotNone(self.added())

    async def async_bluetooth_visit(self, packet):
        reply = self.client.post("/api/bluetooth-visits", json=packet)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()


class OfferTests(Asked, unittest.TestCase):
    """The app offers to make a group of the two, until someone says yes or no."""

    def setUp(self):
        super().setUp()
        self.new.wake()
        self.press()
        self.press()

    def test_no_is_remembered(self):
        new = self.added()["id"]
        self.assertEqual(self.client.delete(f"/api/devices/{new}/group-offer").status_code, 204)
        self.assertIsNone(self.added()["added_with"])
        self.assertEqual(self.client.delete("/api/devices/nothing/group-offer").status_code, 404)

    def test_a_group_answers_it(self):
        new = self.added()["id"]
        body = {"name": "Two", "device_ids": [new, self.wall], "gap_mm": 0}
        self.assertEqual(self.client.post("/api/groups", json=body).status_code, 201)
        self.assertIsNone(self.added()["added_with"])
        self.assertEqual((self.added()["group"]["index"], self.device(self.wall)["group"]["index"]), (0, 1))


class PictureTests(unittest.TestCase):
    def test_nothing_is_cut_off(self):
        """Each variant has its own words, so they all differ, and the edges stay white."""
        looks = [
            {"twice": twice, "more": more, "portrait": portrait}
            for twice in (False, True)
            for more in (False, True)
            for portrait in (False, True)
        ]
        images = [add_frame_image("PicPak 88:88", 2, **look) for look in looks]
        self.assertEqual(len({image.tobytes() for image in images}), len(looks))
        for image, look in zip(images, looks, strict=True):
            self.assertEqual(image.size, (300, 400) if look["portrait"] else (400, 300))
            ink = ImageChops.invert(image.convert("L")).getbbox()
            self.assertGreaterEqual(min(ink[0], ink[1]), 8)
            self.assertLessEqual((ink[2], ink[3]), (image.width - 8, image.height - 4))


if __name__ == "__main__":
    unittest.main()
