"""The temperature of every room. Home Assistant itself is never asked here, and the house is made up."""

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from fastapi import HTTPException
from fastapi.testclient import TestClient

from eink_studio import rooms
from eink_studio.config import Settings
from eink_studio.main import create_app
from eink_studio.refresh import _refresh_dynamic_designs
from eink_studio.render import rooms as drawing, words
from eink_studio.render.templates import create_template
from eink_studio.rooms import CELSIUS, FAHRENHEIT, Room, comfort, read_rooms


def sensor(name, value, unit=CELSIUS, device_class="temperature"):
    attrs = {"friendly_name": name, "unit_of_measurement": unit, "device_class": device_class}
    source = "sensor." + name.lower().replace(" ", "_")
    return {"entity_id": source, "state": str(value), "attributes": attrs}


def other(source, name, **attrs):
    return {"entity_id": source, "state": "on", "attributes": {"friendly_name": name, **attrs}}


HOUSE = [
    sensor("Hall temperature", 14.6),
    sensor("Kitchen thermometer", 22.9),
    sensor("Kitchen fridge temperature", 4),
    sensor("Living room temperature", 21.04),
    sensor("Bedroom window temperature", 12),
    sensor("Bedroom temperature", 17.4),
    sensor("Attic temperature", "unavailable"),
    sensor("Printer temperature", 41),
    sensor("Garden temperature", 3.4),
    sensor("Living room humidity", 55, "%", "humidity"),
    other("climate.bathroom", "Bathroom", current_temperature=22.5, temperature=21),
    other("climate.living_room", "Living room", current_temperature=20),
    other("climate.no_thermometer", "Towel rail"),
    other("weather.home", "Home", temperature=2.6, temperature_unit=CELSIUS),
    other("light.hall", "Hall"),
]
PLACES = {
    "sensor.hall_temperature": ("Hall", "Ground floor"),
    "sensor.kitchen_thermometer": ("Kitchen", "Ground floor"),
    "sensor.kitchen_fridge_temperature": ("Kitchen", "Ground floor"),
    "sensor.living_room_temperature": ("Living room", "Ground floor"),
    "sensor.bedroom_window_temperature": ("Bedroom", "First floor"),
    "sensor.bedroom_temperature": ("Bedroom", "First floor"),
    "sensor.attic_temperature": ("Attic", "Top floor"),
    "sensor.garden_temperature": ("Garden", ""),
    "climate.bathroom": ("Bathroom", "First floor"),
    "climate.living_room": ("Living room", "Ground floor"),
}
CHOSEN = [
    "sensor.attic_temperature|Attic|Top floor|14|24",
    "climate.bathroom|Bathroom|First floor|20|24",
    "sensor.bedroom_temperature|Bedroom|First floor|16|19",
    "sensor.hall_temperature|Hall|Ground floor|15|21",
    "sensor.kitchen_thermometer|Kitchen|Ground floor|18|22",
    "sensor.living_room_temperature|Living room|Ground floor|19|22",
]


class ReadingTests(unittest.TestCase):
    def test_lines_as_the_item_keeps_them(self):
        text = "sensor.a|Attic|Top|14|24\nsensor.b|Hall||22.5|15\n\nsensor.c\nsensor.d|Shed||x|\n|No sensor|"
        found = read_rooms(text)
        self.assertEqual(
            found,
            [
                Room("sensor.a", "Attic", "Top", 14, 24),
                Room("sensor.b", "Hall", "", 15, 22.5),  # the wrong way round
                Room("sensor.d", "Shed"),
            ],
        )
        self.assertEqual(read_rooms(rooms.rooms_text(found)), found)
        self.assertEqual(rooms.rooms_text([Room("sensor.a", "Up | down\n", "")]), "sensor.a|Up down|||")
        self.assertEqual(len(read_rooms("sensor.a|A\n" * 30)), rooms.MOST)
        self.assertEqual(read_rooms(None), [])

    def test_a_temperature_in_the_unit_of_the_home(self):
        for state, unit, want in (
            (sensor("A", 20), CELSIUS, 20),
            (sensor("A", 20), FAHRENHEIT, 68),
            (sensor("A", 68, FAHRENHEIT), CELSIUS, 20),
            (sensor("A", "unknown"), CELSIUS, None),
            (sensor("A", "nan"), CELSIUS, None),
            (sensor("A", 55, "%"), CELSIUS, None),
            (other("climate.a", "A", current_temperature=70), FAHRENHEIT, 70),
            (other("climate.a", "A", current_temperature=None), CELSIUS, None),
            (other("weather.a", "A", temperature=50, temperature_unit=FAHRENHEIT), CELSIUS, 10),
            (other("light.a", "A", temperature=50), CELSIUS, None),
            (None, CELSIUS, None),
        ):
            self.assertEqual(rooms.temperature(state, unit), want, (state, unit))

    def test_a_small_change_does_not_move_a_reading(self):
        room = [Room("sensor.a", "A")]

        def said(value, before="", unit=CELSIUS, outdoor=""):
            states = {"sensor.a": {**sensor("A", value, unit), "entity_id": "sensor.a"}}
            return rooms.readings_text(room if not outdoor else [], outdoor, states, before, unit)

        self.assertEqual(said(20.3), "sensor.a 20.5")
        self.assertEqual(said(20.24), "sensor.a 20")
        for hovering in (19.7, 20.24, 20.26, 20.34):
            self.assertEqual(said(hovering, "sensor.a 20"), "sensor.a 20")
        self.assertEqual(said(20.4, "sensor.a 20"), "sensor.a 20.5")
        self.assertEqual(said(3.4, outdoor="sensor.a"), "sensor.a 3")
        self.assertEqual(said(-0.2, outdoor="sensor.a"), "sensor.a 0")
        self.assertEqual(said(70.4, unit=FAHRENHEIT), "sensor.a 70")
        self.assertEqual(said("unavailable", "sensor.a 20"), "")


class ProposalTests(unittest.TestCase):
    def test_comfort_goes_by_the_name_of_the_room(self):
        for names, zone in (
            (
                ("Living room", "Woonkamer", "Eetkamer", "Office", "Study", "Werkkamer", "Wohnzimmer"),
                (19, 22),
            ),
            (("Kids' bedroom", "Nursery", "Kinderkamer", "Kinderzimmer"), (17, 20)),
            (("Bedroom", "Guest room", "Slaapkamer", "Logeerkamer", "Schlafzimmer"), (16, 19)),
            (("Bathroom", "Badkamer", "Badezimmer", "Douche"), (20, 24)),
            (("Kitchen", "Keuken", "Küche"), (18, 22)),
            (("Hall", "Hallway", "Hal", "Overloop", "Toilet", "WC", "Bijkeuken", "Laundry"), (15, 21)),
            (("Attic", "Zolder", "Kelder", "Storage"), (14, 24)),
            (("Garage", "Schuur", "Garden shed"), (5, 26)),
            (("Room 4", "Emma"), (18, 22)),
        ):
            for name in names:
                self.assertEqual(comfort(name), zone, name)
        self.assertEqual(comfort("Living room", FAHRENHEIT), (66, 72))

    def test_a_house_from_top_to_bottom(self):
        found = rooms.candidates(HOUSE, PLACES, CELSIUS)
        self.assertEqual(rooms.rooms_text(rooms.propose(found)).splitlines(), CHOSEN)
        by = {choice["entity_id"]: choice for choice in found}
        self.assertEqual(len(by), 11)  # no humidity, no lamp, no thermostat without a thermometer
        self.assertFalse(by["sensor.printer_temperature"]["likely"])
        self.assertEqual(by["sensor.printer_temperature"]["room"], "Printer")
        self.assertEqual(by["sensor.kitchen_thermometer"]["value"], "22.9")
        self.assertEqual(
            (by["sensor.attic_temperature"]["value"], by["sensor.attic_temperature"]["unit"]), ("—", "")
        )
        outside = [choice["entity_id"] for choice in rooms.outdoor_choices(HOUSE, found, CELSIUS)]
        self.assertEqual(outside[:2], ["sensor.garden_temperature", "weather.home"])
        self.assertFalse([source for source in outside if source.startswith("climate.")])
        self.assertEqual(len(outside), len(set(outside)))

    def test_floors_in_other_words_and_none_at_all(self):
        def order(places):
            states = [sensor(name, 20) for name in places]
            floors = {"sensor." + name.lower(): (name, floor) for name, floor in places.items()}
            return [room.name for room in rooms.propose(rooms.candidates(states, floors, CELSIUS))]

        dutch = {"Hal": "Begane grond", "Slaapkamer": "Eerste verdieping", "Berging": "Kelder"}
        dutch |= {"Kast": "Tweede verdieping", "Vliering": "Zolder"}
        self.assertEqual(order(dutch), ["Vliering", "Kast", "Slaapkamer", "Hal", "Berging"])
        self.assertEqual(
            order({"Hall": "0", "Den": "-1", "Loft": "2", "Bath": "1"}), ["Loft", "Bath", "Hall", "Den"]
        )
        plain = {name: "" for name in ("Kitchen", "Basement", "Bedroom", "Attic")}
        self.assertEqual(order(plain), ["Attic", "Bedroom", "Kitchen", "Basement"])

    def test_a_large_house_keeps_the_rooms_people_live_in(self):
        names = [f"Storage{i}" for i in range(6)] + [f"Bedroom{i}" for i in range(6)] + ["Office", "Lounge"]
        places = {"sensor." + name.lower(): (name, "") for name in names}
        found = rooms.candidates([sensor(name, 20) for name in names], places, CELSIUS)
        kept = [room.name for room in rooms.propose(found)]
        self.assertEqual(len(kept), rooms.MOST)
        self.assertLessEqual({"Office", "Lounge", *(f"Bedroom{i}" for i in range(6))}, set(kept))


class DrawingTests(unittest.TestCase):
    LINES = "\n".join(CHOSEN)
    SAID = (
        "sensor.attic_temperature 15.5\nclimate.bathroom 22.5\nsensor.bedroom_temperature 21\n"
        "sensor.hall_temperature 14.5\nsensor.living_room_temperature 21\nweather.home 3"
    )

    def setUp(self):
        self.addCleanup(words.use_language, "en")

    def drawn(self, values=None, **how):
        """Every text with the ink it has, and the image."""
        texts, real = [], drawing.t._fit

        def note(draw, text, box, **kwargs):
            texts.append((str(text), kwargs["fill"]))
            return real(draw, text, box, **kwargs)

        base = {"rooms": self.LINES, "readings": self.SAID, "outdoor": "weather.home", "typeface": "Outfit"}
        with patch.object(drawing.t, "_fit", note):
            image = create_template("rooms", {**base, **(values or {})}, **how)
        return dict(texts), image.convert("RGB")

    def test_each_room_has_its_own_comfort(self):
        texts, image = self.drawn()
        black, white = drawing.t._BLACK, drawing.t._WHITE
        for name in ("Attic", "Bathroom", "Bedroom", "Hall", "Kitchen", "Living room", "Outside 3°"):
            self.assertEqual(texts[name], black, name)
        self.assertEqual(texts["22.5°"], black)  # fine in the bathroom
        self.assertEqual(texts["14.5°"], white)  # the hall is too cold
        self.assertEqual(texts["no reading"], black)  # the kitchen
        colours = {colour for _, colour in image.getcolors(1 << 20)}
        self.assertLessEqual({drawing.t._RED, drawing.t._YELLOW}, colours)
        # 21° is fine in the living room and too warm in the bedroom: only the bedroom has red.
        fine, _ = self.drawn({"rooms": CHOSEN[5]})
        warm, image = self.drawn({"rooms": CHOSEN[2]})
        self.assertEqual((fine["21°"], warm["21°"]), (black, white))

    def test_the_words_and_the_comma_of_the_language(self):
        words.use_language("nl")
        texts, _ = self.drawn()
        self.assertLessEqual({"Buiten 3°", "22,5°", "geen meting"}, set(texts))
        texts, _ = self.drawn({"rooms": ""})
        self.assertIn("Nog geen kamers", texts)

    def test_the_scale_stays_the_same_until_a_room_is_outside_it(self):
        self.assertEqual(drawing._axis([15, 23.5], False), (14, 24, 4))
        self.assertEqual(drawing._axis([], False), (14, 24, 4))
        self.assertEqual(drawing._axis([12.5, 27], False), (12, 28, 4))
        self.assertEqual(drawing._axis([-20, 90], False), (10, 30, 4))  # one sensor does not press the rest
        self.assertEqual(drawing._axis([66, 78], True), (56, 80, 8))

    def test_it_fits_every_shape_and_any_number_of_rooms(self):
        for count in (1, 2, 5, 8, 12):
            lines = "\n".join(f"sensor.{i}|A room with a long name {i}|{i // 4}|19|22" for i in range(count))
            said = "\n".join(f"sensor.{i} {12.5 + i * 1.5}" for i in range(count))
            for how in (
                {},
                {"portrait": True},
                {"stale_since": "2026-12-31T10:00:00+01:00"},
                {"layout": (200, 300)},
                {"layout": (400, 120)},
                {"layout": (300, 160)},
                {"resolution": 2},
            ):
                texts, image = self.drawn({"rooms": lines, "readings": said}, **how)
                self.assertIn(f"A room with a long name {count - 1}", texts, how)
                self.assertGreater(len(image.getcolors(1 << 20)), 1)

    def test_no_zone_no_outside_and_other_colours(self):
        texts, _ = self.drawn({"rooms": "climate.bathroom|Bathroom", "outdoor": ""})
        self.assertEqual(texts["22.5°"], drawing.t._BLACK)
        self.assertIn("Temperature", texts)
        self.assertNotIn("Outside 3°", texts)
        texts, _ = self.drawn({"background_colour": "black", "zone_colour": "red"})
        self.assertEqual((texts["Hall"], texts["22.5°"]), (drawing.t._WHITE, drawing.t._WHITE))


class AppTests(unittest.TestCase):
    """The item in the app, with a Home Assistant that is made up."""

    token = "synthetic"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(Path(folder.name), "error", False, self.token, None)
        self.states, self.asked, self.unit = json.loads(json.dumps(HOUSE)), [], CELSIUS

        async def get(settings, endpoint, query=None):
            self.asked.append(endpoint)
            if isinstance(self.states, Exception):
                raise self.states
            return {"unit_system": {"temperature": self.unit}} if endpoint == "config" else self.states

        async def template(settings, text):
            return "\n".join(f"{source}\t{area}\t{floor}" for source, (area, floor) in PLACES.items())

        for name, fake in (("_ha_api_get", get), ("_ha_template", template)):
            patcher = patch(f"eink_studio.ha_client.{name}", fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.asked.clear()

    def fill(self, picked=False, **values):
        body = {"template_id": "rooms", "values": values, "refresh": {"rooms": True}, "picked": picked}
        return self.client.post("/api/home-assistant/fill", json=body)

    def save(self, values, refresh=None):
        data = {"name": "House", "template_id": "rooms", "values": json.dumps(values)}
        data["source_refresh"] = json.dumps(
            refresh or {"enabled": True, "interval_minutes": 15, "rooms": True}
        )
        return self.client.post("/api/designs/template", data=data)


class HomeTests(AppTests):
    def test_what_there_is_to_choose(self):
        found = self.client.get("/api/home-assistant/rooms").json()
        self.assertEqual(found["unit"], CELSIUS)
        self.assertEqual(found["rooms"][0]["entity_id"], "sensor.bedroom_temperature")
        self.assertEqual(found["outdoor"][0]["entity_id"], "sensor.garden_temperature")

    def test_a_new_item_starts_with_the_house(self):
        filled = self.fill(picked=True, rooms="", outdoor="").json()
        self.assertEqual(filled["rooms"].splitlines(), CHOSEN)
        self.assertEqual((filled["outdoor"], filled["unit"]), ("sensor.garden_temperature", CELSIUS))
        said = filled["readings"].splitlines()
        self.assertIn("sensor.living_room_temperature 21", said)
        self.assertIn("climate.bathroom 22.5", said)
        self.assertIn("sensor.garden_temperature 3", said)
        self.assertFalse([line for line in said if "attic" in line])

    def test_your_own_rooms_stay_yours(self):
        mine = "sensor.hall_temperature|My hall|Down|10|12"
        for picked in (True, False):
            filled = self.fill(picked=picked, rooms=mine, outdoor="", unit=CELSIUS).json()
            self.assertEqual((filled["rooms"], filled["outdoor"]), (mine, ""))
            self.assertEqual(filled["readings"], "sensor.hall_temperature 14.5")
        self.assertEqual(self.fill(rooms="", outdoor="").json()["rooms"], "")  # all left out, and it stays so

    def test_a_home_in_fahrenheit(self):
        self.unit = FAHRENHEIT
        filled = self.fill(picked=True, rooms="", outdoor="").json()
        self.assertIn("sensor.living_room_temperature|Living room|Ground floor|66|72", filled["rooms"])
        self.assertIn("sensor.living_room_temperature 70", filled["readings"])

    def test_a_home_without_areas_has_nothing_to_propose(self):
        with patch("eink_studio.ha_client._ha_template", side_effect=HTTPException(400, "no")):
            filled = self.fill(picked=True, rooms="", outdoor="").json()
            self.assertEqual(filled["rooms"], "")
            self.assertEqual(len(self.client.get("/api/home-assistant/rooms").json()["rooms"]), 11)

    def test_it_follows_the_house_and_rests_when_nothing_changes(self):
        values = self.fill(picked=True, rooms="", outdoor="").json()
        saved = self.save(values)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertTrue(saved.json()["source_refresh"]["rooms"])
        id_ = saved.json()["id"]
        self.client.post("/api/devices/simulator/show", json={"design_id": id_})
        start = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)

        def after(minutes):
            asyncio.run(_refresh_dynamic_designs(self.settings, start + timedelta(minutes=minutes)))
            item = next(d for d in self.client.get("/api/designs").json() if d["id"] == id_)
            return self.client.get("/api/devices/simulator/frame").content, item

        def living(value):
            next(s for s in self.states if s["entity_id"] == "sensor.living_room_temperature")["state"] = (
                value
            )

        before, item = after(0)
        self.asked.clear()
        living("21.2")
        frame, same = after(16)
        self.assertEqual((frame, same["updated_at"]), (before, item["updated_at"]))
        self.assertEqual(self.asked, ["states"])  # one question for the whole house
        living("23.1")
        warm, item = after(32)
        self.assertNotEqual(warm, before)
        self.assertIn("sensor.living_room_temperature 23", item["config"]["readings"])
        # Home Assistant starts again: nothing has a temperature yet, and the last picture stays.
        for state in self.states:
            state["state"] = "unavailable"
            state["attributes"].pop("current_temperature", None)
        frame, item = after(48)
        self.assertEqual(frame, warm)
        self.assertEqual(item["source_refresh_error"], "None of the rooms has a temperature now")

    def test_only_this_item_follows_rooms(self):
        for template, value in (("text", True), ("rooms", "sensor.a")):
            data = {"name": "A", "template_id": template, "values": json.dumps({"text": "A"})}
            data["source_refresh"] = json.dumps({"enabled": True, "interval_minutes": 15, "rooms": value})
            self.assertEqual(self.client.post("/api/designs/template", data=data).status_code, 422)

    def test_a_large_house_fits_in_the_item(self):
        lines = "\n".join(f"sensor.{i}{'x' * 200}|{'n' * 40}|{'f' * 40}|19.5|22.5" for i in range(rooms.MOST))
        said = "\n".join(f"sensor.{i}{'x' * 200} 21.5" for i in range(rooms.MOST + 1))
        saved = self.save({"rooms": lines, "readings": said, "unit": CELSIUS, "outdoor": ""})
        self.assertEqual(saved.status_code, 201, saved.text)


class WithoutHomeAssistant(AppTests):
    token = None

    def test_it_needs_home_assistant(self):
        values = {"rooms": "\n".join(CHOSEN), "readings": "sensor.hall_temperature 15"}
        self.assertEqual(self.save(values).status_code, 422)
        saved = self.save(values, {"enabled": False})  # such as from a copy of a library
        self.assertEqual(saved.status_code, 201, saved.text)
        refresh = {"enabled": True, "interval_minutes": 15, "rooms": True}
        changed = self.client.put(f"/api/designs/{saved.json()['id']}", json={"source_refresh": refresh})
        self.assertEqual(changed.status_code, 422)


if __name__ == "__main__":
    unittest.main()
