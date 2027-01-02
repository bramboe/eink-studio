"""Rules that tell you something: words of your own, only after a while, and there until someone presses."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PIL import ImageChops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import rule_messages, scheduler  # noqa: E402
from eink_studio.render.templates import create_template  # noqa: E402
from test_add_by_button import RED, Asked, question  # noqa: E402
from test_rules import Clock, Rules  # noqa: E402
from test_wifi_frames import Paired  # noqa: E402

WASHER, DRYER = "sensor.washer_power", "sensor.dryer_power"
DONE = {"type": "state", "entity_id": WASHER, "below": 5, "for_minutes": 3}
LAUNDRY = {"title": "The laundry is done", "text": "Press when you have seen this"}


class MessageTests(Rules, unittest.TestCase):
    def setUp(self):
        super().setUp()

        async def entity(_settings, id_):
            return {
                "entity_id": id_,
                "state": self.states.get(id_),
                "attributes": self.attributes.get(id_, {}),
            }

        asked = patch.object(scheduler.ha_client, "_ha_entity", entity)
        asked.start()
        self.addCleanup(asked.stop)

    def message(self, title="The laundry is done", name="Laundry", trigger=DONE, **more):
        body = {
            "name": name,
            "message": {**LAUNDRY, "title": title},
            "trigger": trigger,
            "target_device_ids": [self.screen],
            "duration": "until_press",
            **more,
        }
        response = self.client.post("/api/rules", json=body)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def round(self, clock, **states):
        """One round with the power of these sensors, in watts, or another state."""
        self.states.update({f"sensor.{name}_power": str(state) for name, state in states.items()})
        return self.at(clock)

    def press(self, screen=None, press="single"):
        Clock.moment = Clock.moment.replace(second=30)
        with patch.object(scheduler, "datetime", Clock):
            reply = self.client.post(f"/api/devices/{screen or self.screen}/press", json={"press": press})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()["action"]

    def shown(self):
        """What is on the two screens that take part."""
        found = {d["name"]: d["current_item"] for d in self.client.get("/api/devices").json()}
        return {name: (found[name] or {}).get("name") for name in ("Living room", "Hall") if name in found}

    def said(self, rule):
        return self.client.get(f"/api/designs/{rule['design_id']}").json()["config"]

    def test_a_machine_is_done_until_someone_has_seen_it(self):
        rule = self.message()
        # It stands still when you save the rule: that is no news, however long it takes.
        self.assertEqual(self.round("08:00", washer=1), "Menu")
        self.assertEqual(self.round("08:30"), "Menu")
        self.assertEqual(self.round("09:00", washer=1800), "Menu")
        self.assertEqual(self.round("09:30", washer=2), "Menu")  # it soaks for a moment
        self.assertEqual(self.round("09:32"), "Menu")
        self.assertEqual(self.round("09:32:30", washer=400), "Menu")
        self.assertEqual(self.round("10:00", washer=1), "Menu")
        self.assertEqual(self.round("10:02:45"), "Menu")
        self.assertEqual(self.round("10:03"), "Laundry")
        self.assertEqual(self.said(rule)["about_at"], "2026-01-05T10:03")
        self.assertEqual(self.round("19:00"), "Laundry")
        self.assertEqual(self.press(), "dismiss")
        self.assertEqual(self.shown()["Living room"], "Menu")
        self.assertEqual(self.round("19:01"), "Menu")
        self.assertNotEqual(self.press(), "dismiss")  # the button does its own work again
        # The next wash.
        self.round("20:00", washer=1800)
        self.round("21:00", washer=1)
        self.assertEqual(self.round("21:03"), "Laundry")

    def test_it_leaves_every_screen_at_once(self):
        hall = self.client.post("/api/devices", json={"name": "Hall"}).json()["id"]
        self.message(target_device_ids=[self.screen, hall])
        self.round("09:00", washer=1800)
        self.round("10:00", washer=1)
        self.round("10:03")
        self.assertEqual(self.shown(), {"Living room": "Laundry", "Hall": "Laundry"})
        self.assertNotEqual(self.press(hall, "double"), "dismiss")  # only a single press is for the message
        self.assertEqual(self.shown(), {"Living room": "Laundry", "Hall": "Laundry"})
        self.press(hall)
        self.assertEqual(self.shown(), {"Living room": "Menu", "Hall": None})

    def test_taking_it_away_in_the_app(self):
        hall = self.client.post("/api/devices", json={"name": "Hall"}).json()["id"]
        self.message(target_device_ids=[self.screen, hall])
        self.round("09:00", washer=1800)
        self.round("10:00", washer=1)
        self.round("10:03")
        # Something else by hand on one screen: the message stays on the other one.
        change = {"device_ids": [hall], "assignment": {"type": "item", "item_id": self.items["Photo"]}}
        self.assertEqual(self.client.post("/api/devices/assign", json=change).status_code, 200)
        self.round("10:04")
        self.assertEqual(self.shown(), {"Living room": "Laundry", "Hall": "Photo"})
        # Also after another rule: what you chose comes back there, and not the message.
        alarm = {"type": "time", "at": "10:30"}
        self.message("Alarm", "Alarm", alarm, target_device_ids=[hall], duration=600)
        self.round("10:30")
        self.assertEqual(self.shown(), {"Living room": "Laundry", "Hall": "Alarm"})
        self.round("10:40")
        self.assertEqual(self.shown(), {"Living room": "Laundry", "Hall": "Photo"})
        with patch.object(scheduler, "datetime", Clock):
            self.client.post(f"/api/devices/{self.screen}/playback", json={"action": "return"})
        self.assertEqual(self.shown(), {"Living room": "Menu", "Hall": "Photo"})

    def test_one_rule_for_two_machines(self):
        self.attributes = {
            WASHER: {"friendly_name": "Washing machine", "unit_of_measurement": "W"},
            DRYER: {"friendly_name": "Dryer", "unit_of_measurement": "W"},
        }
        trigger = {"type": "state", "entity_ids": [WASHER, DRYER], "below": 5, "for_minutes": 3}
        rule = self.message("Done: {name}", trigger=trigger)
        self.round("09:00", washer=1800, dryer=0)
        self.round("10:00", washer=1)
        self.assertEqual(self.round("10:03"), "Laundry")  # the dryer stood still all the time
        said = self.said(rule)
        self.assertEqual((said["title"], said["about_name"]), ("Done: {name}", "Washing machine"))
        self.assertEqual(said["about_value"], "1 W")
        self.round("10:30", dryer=900)
        self.round("11:30", dryer=0)
        self.round("11:33")
        self.assertEqual(self.said(rule)["about_name"], "Washing machine, Dryer")
        self.press()
        self.round("12:00", dryer=900)
        self.round("13:00", dryer=0)
        self.assertEqual(self.round("13:03"), "Laundry")
        self.assertEqual(self.said(rule)["about_name"], "Dryer")

    def test_a_value_stays_with_its_unit(self):
        for unit, said in (("°C", "31.2°C"), ("%", "31.2%"), ("W", "31.2 W"), ("", "31.2")):
            attic = {"state": "31.2", "attributes": {"unit_of_measurement": unit}}
            filled = rule_messages.about({"sensor.attic": attic}, datetime(2026, 1, 5, 10, 3))
            self.assertEqual(filled["about_value"], said)

    def test_all_together_count_as_one(self):
        both = {"type": "state", "entity_ids": [WASHER, DRYER], "match": "all", "below": 5, "for_minutes": 3}
        self.message(trigger=both)
        self.round("09:00", washer=1800, dryer=900)
        self.round("10:00", washer=1)
        self.assertEqual(self.round("10:10"), "Menu")
        self.round("11:00", dryer=1)
        self.assertEqual(self.round("11:02"), "Menu")
        self.assertEqual(self.round("11:03"), "Laundry")
        self.press()
        self.assertEqual(self.round("12:00"), "Menu")

    def test_what_was_left_open(self):
        windows = ["binary_sensor.kitchen", "binary_sensor.attic"]
        self.attributes = {id_: {"friendly_name": id_[14:].title()} for id_ in windows}
        self.states.update(dict.fromkeys(windows, "off"))
        trigger = {"type": "state", "entity_ids": windows, "to_state": "on", "for_minutes": 10}
        rule = self.message("Open: {name}", "Windows", trigger, duration="until_change")
        self.round("20:00")
        self.states["binary_sensor.kitchen"] = "on"
        self.assertEqual(self.round("20:01"), "Menu")
        self.states.update({"binary_sensor.kitchen": "off", "binary_sensor.attic": "on"})
        self.assertEqual(self.round("20:08"), "Menu")
        self.assertEqual(self.round("20:12"), "Menu")  # neither of them was open for ten minutes
        self.states["binary_sensor.kitchen"] = "on"
        self.assertEqual(self.round("20:18"), "Windows")
        self.assertEqual(self.said(rule)["about_name"], "Attic")
        self.assertEqual(self.round("20:28"), "Windows")
        self.assertEqual(self.said(rule)["about_name"], "Kitchen, Attic")
        self.states["binary_sensor.attic"] = "off"
        self.assertEqual(self.round("20:40"), "Windows")
        self.assertEqual(self.said(rule)["about_name"], "Kitchen")
        # Home Assistant restarts: that is no news.
        self.states["binary_sensor.kitchen"] = "unavailable"
        self.assertEqual(self.round("20:41"), "Windows")
        self.states["binary_sensor.kitchen"] = "off"
        self.assertEqual(self.round("20:42"), "Menu")

    def test_open_when_you_save_it_counts_when_it_stays_until_it_changes(self):
        window = {"type": "state", "entity_id": "binary_sensor.attic", "to_state": "on", "for_minutes": 10}
        self.states["binary_sensor.attic"] = "on"
        self.message("Open", "Window", window, duration="until_change")
        self.assertEqual(self.round("20:00"), "Menu")
        self.assertEqual(self.round("20:10"), "Window")

    def test_quiet_hours_put_it_off(self):
        self.message(quiet_start="23:00", quiet_end="07:00")
        self.round("22:00", washer=1800)
        self.round("23:30", washer=1)
        self.assertEqual(self.round("23:40"), "Menu")
        self.assertEqual(self.round(datetime(2026, 1, 6, 6, 59)), "Menu")
        self.assertEqual(self.round(datetime(2026, 1, 6, 7, 0)), "Laundry")
        self.assertEqual(self.round(datetime(2026, 1, 6, 23, 30)), "Laundry")  # still waiting for someone

    def test_it_comes_back_after_another_rule(self):
        self.message()
        self.message("Alarm", "Alarm", {"type": "time", "at": "10:30"}, duration=600)
        self.round("09:00", washer=1800)
        self.round("10:00", washer=1)
        self.assertEqual(self.round("10:03"), "Laundry")
        self.assertEqual(self.round("10:30"), "Alarm")
        self.assertEqual(self.round("10:40"), "Laundry")
        self.press()
        self.assertEqual(self.round("10:41"), "Menu")

    def test_a_message_until_a_time(self):
        """Words of your own on a rule between two times: written once, and a press does not end it."""
        evening = {"type": "time", "at": "17:00", "until": "21:00"}
        rule = self.message("Dinner at six", "Dinner", evening, duration=600)
        self.assertEqual((rule["trigger"], rule["duration"]), (evening, 4 * 3600))
        self.message("Alarm", "Alarm", {"type": "time", "at": "18:00"}, duration=600)
        self.assertEqual(self.round("17:00"), "Dinner")
        self.assertEqual(self.round("18:00"), "Alarm")
        self.assertEqual(self.round("18:10"), "Dinner")
        self.assertEqual(self.said(rule)["about_at"], "2026-01-05T17:00")
        self.assertNotEqual(self.press(), "dismiss")
        self.assertEqual(self.round("21:00"), "Menu")

    def test_a_bin_until_someone_presses(self):
        """A waste item follows its own dates, and can wait for a press like a message."""
        self.bins("every 2 weeks from 6-1-2026 GFT")
        trigger = {"type": "time", "at": "17:00", "waste": "day_before"}
        self.rule("Photo", "on", trigger=trigger, duration="until_press")
        self.assertEqual(self.round("16:59"), "Menu")
        self.assertEqual(self.round("17:00"), "Bins")
        self.assertEqual(self.round(datetime(2026, 1, 6, 12, 0)), "Bins")
        self.assertEqual(self.press(), "dismiss")
        self.assertEqual(self.round(datetime(2026, 1, 6, 17, 0)), "Menu")
        self.assertEqual(self.round(datetime(2026, 1, 12, 17, 0)), "Menu")  # the week without a collection
        self.assertEqual(self.round(datetime(2026, 1, 19, 17, 0)), "Bins")

    def test_it_ends_when_the_rule_does(self):
        def wash(day):
            self.round(datetime(2026, 1, day, 9, 0), washer=1800)
            self.round(datetime(2026, 1, day, 10, 0), washer=1)
            self.assertEqual(self.round(datetime(2026, 1, day, 10, 3)), "Laundry")

        rule = self.message()
        wash(5)
        self.client.put(f"/api/rules/{rule['id']}", json={**rule, "enabled": False})
        self.assertEqual(self.round(datetime(2026, 1, 5, 10, 4)), "Menu")
        self.client.put(f"/api/rules/{rule['id']}", json={**rule, "enabled": True})
        self.assertEqual(self.round(datetime(2026, 1, 5, 10, 30)), "Menu")
        wash(6)
        self.client.delete(f"/api/rules/{rule['id']}")
        self.assertEqual(self.round(datetime(2026, 1, 6, 10, 4)), "Menu")
        self.client.post(f"/api/rules/{rule['id']}/undo-delete")
        self.assertEqual(self.round(datetime(2026, 1, 6, 10, 5)), "Menu")
        wash(7)

    def test_a_chore_at_a_time_waits_too(self):
        bins = {"type": "time", "at": "19:00", "days": [0]}
        rule = self.message("Put the bins out", "Bins", bins)
        self.assertEqual(self.round("18:59"), "Menu")
        # The app was away at seven; someone should still put them out.
        with patch.dict(rule, updated_at="2026-01-01T00:00:00+00:00"):
            path = self.settings.data_dir / "rules.json"
            path.write_text(path.read_text().replace(self.saved_at(), rule["updated_at"]))
        self.assertEqual(self.round("21:00"), "Bins")
        self.assertEqual(self.round(datetime(2026, 1, 6, 9, 0)), "Bins")
        self.assertEqual(self.press(), "dismiss")
        self.assertEqual(self.round(datetime(2026, 1, 6, 9, 1)), "Menu")
        self.assertEqual(self.round(datetime(2026, 1, 12, 19, 0)), "Bins")

    def saved_at(self):
        return self.client.get("/api/rules").json()[0]["updated_at"]

    def test_trying_it(self):
        rule = self.message(enabled=False)
        self.round("10:00", washer=1)
        for minute in (1, 30):
            if minute == 1:
                with patch.object(scheduler, "datetime", Clock):
                    self.client.post(f"/api/rules/{rule['id']}/test")
            self.assertEqual(self.round(f"10:{minute:02}"), "Laundry")  # as the real one, until a press
        self.press()
        self.assertEqual(self.round("10:31"), "Menu")

    def test_trying_one_that_is_not_so_now(self):
        door = {"type": "state", "entity_id": "binary_sensor.door", "to_state": "on"}
        self.states["binary_sensor.door"] = "off"
        rule = self.message("Open", "Door", door, duration="until_change")
        self.round("10:00")
        with patch.object(scheduler, "datetime", Clock):
            self.client.post(f"/api/rules/{rule['id']}/test")
        self.assertEqual(self.round("10:01"), "Door")
        self.assertEqual(self.round("10:02"), "Menu")

    def test_the_words_are_an_item_in_the_library(self):
        self.attributes[WASHER] = {"friendly_name": "Washer", "unit_of_measurement": "W"}
        self.states[WASHER] = "3.25"
        count = len(self.client.get("/api/designs").json())
        rule = self.message("{name} is done, {value}")
        said = self.said(rule)
        self.assertEqual((said["about_name"], said["about_value"]), ("Washer", "3.2 W"))
        item = self.client.get(f"/api/designs/{rule['design_id']}").json()
        self.assertEqual(
            (item["template"], item["name"], item["config"]["header_colour"]),
            ("notification", "Laundry", "red"),
        )
        # Other words go in the same item, and the editor leaves what was filled in alone.
        words = {"title": "Laundry", "text": "", "colour": "yellow"}
        changed = self.client.put(f"/api/rules/{rule['id']}", json={**rule, "message": words}).json()
        self.assertEqual(changed["design_id"], rule["design_id"])
        self.assertEqual((self.said(rule)["title"], self.said(rule)["header_colour"]), ("Laundry", "yellow"))
        self.client.put(f"/api/designs/{rule['design_id']}", json={"config": {"title": "{name}"}})
        self.assertEqual(
            self.said(rule), {**{k: v for k, v in said.items() if k[:6] == "about_"}, "title": "{name}"}
        )
        self.assertEqual(len(self.client.get("/api/designs").json()), count + 1)

    def test_what_is_refused_leaves_nothing_behind(self):
        count = len(self.client.get("/api/designs").json())
        body = {"name": "R", "trigger": DONE, "target_device_ids": [self.screen], "message": LAUNDRY}
        for words, change in (
            ("Write a message", {"message": {"title": " "}}),
            ("Write a message", {"message": {"title": "x" * 81}}),
            ("second line", {"message": {**LAUNDRY, "text": "x" * 201}}),
            ("red, yellow or black", {"message": {**LAUNDRY, "colour": "blue"}}),
            ("a title and a text", {"message": "Done"}),
            ("how long it has to be so", {"trigger": {**DONE, "for_minutes": 1441}}),
            ("how long it has to be so", {"trigger": {**DONE, "for_minutes": "3"}}),
            ("until someone presses", {"duration": "forever"}),
            ("linked item", {"message": None, "design_id": ["x"]}),
            (
                "Until the state changes",
                {"duration": "until_change", "trigger": {"type": "time", "at": "08:00"}},
            ),
        ):
            response = self.client.post("/api/rules", json={**body, **change})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn(words, response.json()["detail"])
        self.assertEqual(len(self.client.get("/api/designs").json()), count)

    def test_it_says_the_same_wherever_it_is_drawn(self):
        filled = {"about_name": "Attic", "about_value": "31 °C", "about_at": "2026-01-05T10:03"}

        def same(one, other):
            return not ImageChops.difference(
                create_template("notification", one), create_template("notification", other)
            ).getbbox()

        plain = {"title": "Attic is 31 °C", "subtitle": "Attic", "about_at": "2026-01-05T10:03"}
        self.assertTrue(same({"title": "{name} is {value}", "subtitle": "{name}", **filled}, plain))
        self.assertFalse(same(plain, {**plain, "about_at": "2026-01-06T10:03"}))
        self.assertTrue(same({**plain, "about_at": "soon"}, {**plain, "about_at": None}))


class FrameTests(Paired, unittest.TestCase):
    def test_a_press_takes_away_only_what_was_on_the_panel(self):
        """The frame slept when the message came, so nobody has seen it yet."""
        device = self.add()
        rule = self.client.post(
            "/api/rules",
            json={
                "name": "Bins",
                "message": {"title": "Put the bins out"},
                "trigger": {"type": "time", "at": "19:00"},
                "target_device_ids": [device],
                "duration": "until_press",
            },
        ).json()
        self.frame.wake()
        before = self.frame.panel
        self.client.post(f"/api/rules/{rule['id']}/test")
        self.frame.tap("right")
        self.frame.wake()
        self.assertNotEqual(self.frame.panel, before)
        self.assertNotEqual(self.device(device)["last_press"]["action"], "dismiss")
        self.assertEqual(self.device(device)["current_item"]["name"], "Bins")
        self.frame.tap("right")
        self.frame.wake()
        self.assertEqual(self.device(device)["last_press"]["action"], "dismiss")
        self.assertEqual(self.device(device)["last_press"]["rule_id"], rule["id"])
        self.assertNotEqual((self.device(device)["current_item"] or {}).get("name"), "Bins")


class NewFrameTests(Asked, unittest.TestCase):
    def test_a_press_on_a_message_is_for_the_message(self):
        """Also while a new frame waits to be added, which a press on another frame asks about."""
        rule = self.client.post(
            "/api/rules",
            json={
                "name": "Bins",
                "message": {"title": "Put the bins out"},
                "trigger": {"type": "time", "at": "19:00"},
                "target_device_ids": [self.wall],
                "duration": "until_press",
            },
        ).json()
        self.client.post(f"/api/rules/{rule['id']}/test")
        self.frame.wake()
        self.assertNotEqual(self.frame.panel, RED)
        self.new.wake()
        self.press()
        self.assertEqual((self.presses(), self.frame.panel), (["dismiss"], RED))
        self.press()
        self.assertEqual((self.presses(), self.frame.panel), (["dismiss", "ask_to_add"], question()))


if __name__ == "__main__":
    unittest.main()
