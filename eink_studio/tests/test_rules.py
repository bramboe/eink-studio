"""Rules on Home Assistant states: several entities, hours, and firing once."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import item_bin, scheduler  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

LAMPS = ["light.kitchen", "light.living_room"]


class Clock(datetime):
    moment = datetime(2026, 1, 5, 6, 30)

    @classmethod
    def now(cls, tz=None):
        return cls.moment.astimezone(tz)


class Rules:
    """One screen with a playlist, a few items to show, and entities that get the state you give them."""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        self.states = dict.fromkeys(LAMPS, "off")
        self.attributes = {}
        self.items = {
            name: self.client.post(
                "/api/designs/template", data={"name": name, "template_id": "text", "values": "{}"}
            ).json()["id"]
            for name in ("Menu", "Weather", "Photo")
        }
        self.screen = self.client.get("/api/devices").json()[0]["id"]
        self.client.post(
            "/api/playlists",
            json={"name": "Day", "design_ids": [self.items["Menu"]], "target_device_ids": [self.screen]},
        )

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    def rule(self, item, to_state, match="any", **more):
        response = self.client.post(
            "/api/rules",
            json={
                "name": item,
                "design_id": self.items[item],
                "trigger": {"type": "state", "entity_ids": LAMPS, "match": match, "to_state": to_state},
                "target_device_ids": [self.screen],
                **more,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def at(self, clock, **lamps):
        """One round of the scheduler at this time of day (or a full moment); returns what is on the screen."""
        self.states.update({f"light.{name}": state for name, state in lamps.items()})
        if isinstance(clock, str):
            clock = datetime.fromisoformat(f"2026-01-05T{clock}")
        Clock.moment = clock

        async def entity(_settings, id_):
            return {
                "entity_id": id_,
                "state": self.states.get(id_),
                "attributes": self.attributes.get(id_, {}),
            }

        with (
            patch.object(scheduler, "datetime", Clock),
            patch.object(scheduler.ha_client, "_ha_entity", entity),
        ):
            asyncio.run(scheduler._schedule_tick(self.settings))
        return self.client.get("/api/devices").json()[0]["current_item"]["name"]


class RuleTests(Rules, unittest.TestCase):
    def test_first_light_shows_the_item_once_for_its_time(self):
        self.rule("Weather", "on", duration=1800, quiet_start="11:00", quiet_end="06:00")
        self.assertEqual(self.at("06:50"), "Menu")
        self.assertEqual(self.at("07:00", living_room="on"), "Weather")
        self.assertEqual(self.at("07:10", kitchen="on"), "Weather")  # a second lamp starts nothing again
        self.assertEqual(self.at("07:29"), "Weather")
        # The lamps are still on: the item leaves after its time and does not come back.
        self.assertEqual(self.at("07:30"), "Menu")
        self.assertEqual(self.at("07:31"), "Menu")
        # A new start needs all lamps off first.
        self.at("08:00", kitchen="off", living_room="off")
        self.assertEqual(self.at("08:30", kitchen="on"), "Weather")

    def test_hours_decide_when_a_rule_counts(self):
        self.rule("Weather", "on", duration=1800, quiet_start="11:00", quiet_end="06:00")
        self.assertEqual(self.at("05:50", kitchen="on"), "Menu")
        self.assertEqual(self.at("06:00"), "Weather")  # still on when its hours begin
        self.assertEqual(self.at("06:30"), "Menu")
        self.at("11:30", kitchen="off")
        self.assertEqual(self.at("12:00", kitchen="on"), "Menu")

    def test_all_off_holds_until_a_light_or_the_end_of_its_hours(self):
        self.rule("Photo", "off", "all", duration="until_change", quiet_start="09:00", quiet_end="22:00")
        self.at("21:00", kitchen="on", living_room="on")
        self.assertEqual(self.at("23:00", kitchen="off"), "Menu")
        self.assertEqual(self.at("23:10", living_room="off"), "Photo")
        self.assertEqual(self.at("23:20", kitchen="on"), "Menu")
        self.assertEqual(self.at("23:30", kitchen="off"), "Photo")
        self.assertEqual(self.at(datetime(2026, 1, 6, 8, 59)), "Photo")
        self.assertEqual(self.at(datetime(2026, 1, 6, 9, 0)), "Menu")

    def test_a_lasting_rule_comes_back_after_another_one(self):
        self.rule("Photo", "off", "all", duration="until_change")
        self.client.post(
            "/api/rules",
            json={
                "name": "Alarm",
                "design_id": self.items["Weather"],
                "trigger": {"type": "time", "at": "03:00"},
                "target_device_ids": [self.screen],
                "duration": 600,
            },
        )
        self.assertEqual(self.at("02:50"), "Photo")
        self.assertEqual(self.at("03:00"), "Weather")
        self.assertEqual(self.at("03:10"), "Photo")

    def test_unreachable_lamps_change_nothing_at_first(self):
        self.rule("Photo", "off", "all", duration="until_change")
        self.assertEqual(self.at("20:00", kitchen="on"), "Menu")
        # Home Assistant restarts: the lamp that is on is unreachable, the other one is off.
        self.assertEqual(self.at("20:01", kitchen="unavailable"), "Menu")
        self.assertEqual(self.at("20:02", kitchen="on"), "Menu")
        self.assertEqual(self.at("20:03", kitchen="off"), "Photo")
        self.assertEqual(self.at("20:04", kitchen="unavailable", living_room="unavailable"), "Photo")
        self.assertEqual(self.at("20:30"), "Photo")
        # A lamp without power for longer no longer counts.
        self.assertEqual(self.at("20:31", living_room="on"), "Menu")
        self.assertEqual(self.at("20:32", living_room="off"), "Photo")

    def test_it_shows_once_and_ends_when_switched_off_or_deleted(self):
        rule = self.rule("Photo", "off", "all", duration="until_change")
        self.at("01:00")
        before = len(self.client.get(f"/api/devices/{self.screen}/activity").json())
        for minute in range(1, 6):
            self.assertEqual(self.at(f"01:0{minute}"), "Photo")
        self.assertEqual(len(self.client.get(f"/api/devices/{self.screen}/activity").json()), before)
        self.client.put(f"/api/rules/{rule['id']}", json={**rule, "enabled": False})
        self.assertEqual(self.at("01:10"), "Menu")
        self.client.put(f"/api/rules/{rule['id']}", json={**rule, "enabled": True})
        self.assertEqual(self.at("01:11"), "Photo")
        self.client.delete(f"/api/rules/{rule['id']}")
        self.assertEqual(self.at("01:12"), "Menu")

    def test_deleting_its_item_takes_the_rule_along(self):
        """The screen goes back to its playlist, as when the rule itself is deleted."""
        self.rule("Weather", "on", duration="until_change")
        self.at("20:00", one="on")
        self.assertEqual(self.client.delete(f"/api/designs/{self.items['Weather']}").status_code, 204)
        self.assertEqual(self.client.get("/api/rules").json(), [])
        self.assertEqual(self.at("20:01", one="on"), "Menu")

    def test_an_item_put_on_by_hand_stays(self):
        self.at("10:00")
        self.client.post(
            f"/api/devices/{self.screen}/playback",
            json={"action": "temporary", "item_id": self.items["Weather"], "duration": "manual"},
        )
        self.assertEqual(self.at("15:00"), "Weather")

    def test_saved_trigger(self):
        self.assertEqual(self.rule("Photo", "off", "all")["trigger"]["entity_ids"], LAMPS)
        base = {"name": "R", "design_id": self.items["Menu"], "target_device_ids": [self.screen]}
        single = {"type": "state", "entity_ids": ["light.kitchen"], "match": "all", "to_state": "on"}
        saved = self.client.post("/api/rules", json={**base, "trigger": single}).json()
        self.assertEqual(saved["trigger"], {"type": "state", "entity_id": "light.kitchen", "to_state": "on"})
        for wrong in (
            {"type": "state", "to_state": "on"},
            {"type": "state", "entity_ids": ["kitchen"], "to_state": "on"},
            {"type": "state", "entity_ids": "light.kitchen", "to_state": "on"},
            {"type": "state", "entity_ids": LAMPS, "match": "some", "to_state": "on"},
        ):
            response = self.client.post("/api/rules", json={**base, "trigger": wrong})
            self.assertEqual(response.status_code, 422, wrong)

    def test_a_number_starts_a_rule(self):
        warm = {"type": "state", "entity_id": "sensor.hall", "above": 25}
        self.rule("Weather", "on", trigger=warm, duration="until_change")
        self.states["sensor.hall"] = "24.5"
        self.assertEqual(self.at("08:00"), "Menu")
        self.states["sensor.hall"] = "25"
        self.assertEqual(self.at("08:01"), "Menu")
        self.states["sensor.hall"] = "25.1"
        self.assertEqual(self.at("08:02"), "Weather")
        self.states["sensor.hall"] = "unavailable"
        self.assertEqual(self.at("08:03"), "Weather")
        self.states["sensor.hall"] = "19"
        self.assertEqual(self.at("08:04"), "Menu")

    def test_below_for_every_sensor(self):
        cold = {"type": "state", "entity_ids": ["sensor.a", "sensor.b"], "match": "all", "below": 5.5}
        self.rule("Weather", "on", trigger=cold, duration="until_change")
        self.states.update({"sensor.a": "5", "sensor.b": "6"})
        self.assertEqual(self.at("08:00"), "Menu")
        self.states["sensor.b"] = "-1"
        self.assertEqual(self.at("08:01"), "Weather")
        self.states["sensor.a"] = "a word"
        self.assertEqual(self.at("08:02"), "Menu")

    def test_a_time_on_some_days(self):
        saved = self.rule("Weather", "on", trigger={"type": "time", "at": "07:30", "days": [1, 0, 1]})
        self.assertEqual(saved["trigger"], {"type": "time", "at": "07:30", "days": [0, 1]})
        self.assertEqual(self.at("07:00"), "Menu")
        self.assertEqual(self.at("07:30"), "Weather")  # a Monday
        self.assertEqual(self.at("07:41"), "Menu")
        self.assertEqual(self.at(datetime(2026, 1, 7, 7, 30)), "Menu")  # Wednesday
        with patch.object(scheduler, "datetime", Clock):
            wednesday = datetime(2026, 1, 7, 7, 0).astimezone()
            moments, sure = scheduler._from_rules(self.settings, self.screen, wednesday)
        self.assertEqual([m.replace(tzinfo=None) for m in moments], [datetime(2026, 1, 12, 7, 30)])
        self.assertTrue(sure)
        every = self.rule("Photo", "on", trigger={"type": "time", "at": "07:30", "days": list(range(7))})
        self.assertNotIn("days", every["trigger"])

    def refused(self, words, path="rules", **changes):
        body = {
            "name": "R",
            "design_id": self.items["Menu"],
            "design_ids": [self.items["Menu"]],
            "target_device_ids": [self.screen],
            "trigger": {"type": "time", "at": "07:30"},
            **changes,
        }
        response = self.client.post(f"/api/{path}", json=body)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn(words, response.json()["detail"])

    def test_what_can_never_work_is_refused(self):
        self.refused("Choose a screen", target_device_ids=[])
        self.refused("within the quiet hours", quiet_start="22:00", quiet_end="08:00")
        for path in ("rules", "playlists"):
            self.refused("both a start and an end", path, quiet_start="22:00")
            self.refused("both a start and an end", path, quiet_end="07:00")
        self.refused("at least one day", trigger={"type": "time", "at": "07:30", "days": []})
        door = {"type": "state", "entity_id": "sensor.hall"}
        for wrong in ({}, {"above": 1, "below": 3}, {"above": 1, "to_state": "on"}):
            self.refused("Choose one state", trigger={**door, **wrong})
        for wrong in (True, "25", [1]):
            self.refused("Enter a number", trigger={**door, "above": wrong})
        self.refused("Choose a duration", duration=3000)

    def test_a_rule_without_screens_can_wait_switched_off(self):
        rule = self.rule("Photo", "on", target_device_ids=[], enabled=False)
        response = self.client.post(f"/api/rules/{rule['id']}/test")
        self.assertEqual((response.status_code, "Choose a screen" in response.text), (422, True))
        response = self.client.put(f"/api/rules/{rule['id']}", json={**rule, "enabled": True})
        self.assertEqual(response.status_code, 422)

    def test_undo_a_deleted_rule(self):
        rules = [self.rule(name, "on") for name in ("Weather", "Photo")]
        self.assertEqual(self.client.delete(f"/api/rules/{rules[0]['id']}").status_code, 204)
        back = self.client.post(f"/api/rules/{rules[0]['id']}/undo-delete")
        self.assertEqual(back.status_code, 200, back.text)
        now = self.client.get("/api/rules").json()
        self.assertEqual([r["id"] for r in now], [r["id"] for r in rules])
        self.assertEqual({**now[0], "updated_at": ""}, {**rules[0], "updated_at": ""})
        self.assertEqual(self.client.post(f"/api/rules/{rules[0]['id']}/undo-delete").status_code, 404)

    def test_undo_a_deleted_playlist(self):
        day = self.client.get("/api/playlists").json()[0]
        self.client.delete(f"/api/playlists/{day['id']}")
        self.assertIsNone(self.client.get("/api/devices").json()[0]["assignment"])
        self.client.post(f"/api/playlists/{day['id']}/undo-delete")
        self.assertEqual(self.client.get("/api/playlists").json()[0]["design_ids"], day["design_ids"])
        self.assertEqual(
            self.client.get("/api/devices").json()[0]["assignment"],
            {"type": "playlist", "playlist_id": day["id"]},
        )

    def test_undo_does_not_last(self):
        rule = self.rule("Weather", "on")
        self.client.delete(f"/api/rules/{rule['id']}")
        with patch.object(item_bin, "UNDO_FOR", timedelta(0)):
            self.assertEqual(self.client.post(f"/api/rules/{rule['id']}/undo-delete").status_code, 404)


if __name__ == "__main__":
    unittest.main()
