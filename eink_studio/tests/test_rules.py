"""Rules on Home Assistant states: several entities, hours, and firing once."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import scheduler  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

LAMPS = ["light.kitchen", "light.living_room"]


class Clock(datetime):
    moment = datetime(2026, 1, 5, 6, 30)

    @classmethod
    def now(cls, tz=None):
        return cls.moment.astimezone(tz)


class RuleTests(unittest.TestCase):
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

        async def state(_settings, entity):
            return self.states.get(entity)

        with (
            patch.object(scheduler, "datetime", Clock),
            patch.object(scheduler.ha_client, "_ha_entity_state", state),
        ):
            asyncio.run(scheduler._schedule_tick(self.settings))
        return self.client.get("/api/devices").json()[0]["current_item"]["name"]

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


if __name__ == "__main__":
    unittest.main()
