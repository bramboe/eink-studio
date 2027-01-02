"""Countdowns, birthdays, waste collection and electricity prices."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time as clock
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio import ha_client  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.prices import day_prices  # noqa: E402
from eink_studio.refresh import _refresh_dynamic_designs  # noqa: E402
from eink_studio.render import bins, dates, words  # noqa: E402
from eink_studio.render.templates import create_template  # noqa: E402


def drawn(module, template, values, today):
    """Every text that is drawn, on a day of choice."""

    class Day(date):
        @classmethod
        def today(cls):
            return cls(today.year, today.month, today.day)

    texts, real = [], module.t._fit

    def note(draw, text, box, **how):
        if not how.get("measure"):
            texts.append(str(text))
        return real(draw, text, box, **how)

    with patch.object(module, "date", Day), patch.object(module.t, "_fit", note):
        create_template(template, values)
    return texts


class LineTests(unittest.TestCase):
    def test_dates_as_people_write_them(self):
        for line, expected in {
            "Emma 12-03-2018": ("Emma", 2018, 3, 12),
            "2026-01-05 Paper": ("Paper", 2026, 1, 5),
            "Oma: 21 september": ("Oma", None, 9, 21),
            "12 mrt 1950 Opa Jan": ("Opa Jan", 1950, 3, 12),
            "Noah, 4/7": ("Noah", None, 7, 4),
            "4.7.2020 – Noah": ("Noah", 2020, 7, 4),
            "Bus 12 on 3 May": ("Bus 12 on", None, 5, 3),
            "Lou (29-2-2020)": ("Lou", 2020, 2, 29),
        }.items():
            self.assertEqual(dates.read_line(line), expected, line)
        for line in ("Emma", "Emma 31-2", "Emma 12-13", "Phone 06-12345678", ""):
            self.assertIsNone(dates.read_line(line), line)

    def test_the_next_time_a_day_comes(self):
        today = date(2026, 12, 31)
        self.assertEqual(dates.next_time(12, 31, today), today)
        self.assertEqual(dates.next_time(12, 30, today), date(2027, 12, 30))
        self.assertEqual(dates.next_time(2, 29, today), date(2027, 2, 28))
        self.assertEqual(dates.next_time(2, 29, date(2028, 1, 1)), date(2028, 2, 29))


class RepeatTests(unittest.TestCase):
    TODAY = date(2027, 1, 1)  # a Friday

    def days(self, text, today=TODAY):
        return [(day.isoformat(), *names) for day, names in dates.collections(text, today)]

    def test_a_day_of_the_week(self):
        tuesdays = ["2027-01-05", "2027-01-12", "2027-01-19", "2027-01-26", "2027-02-02"]
        for line in ("every Tuesday GFT", "GFT elke dinsdag", "Elke di: GFT", "jeden Dienstag GFT"):
            self.assertEqual(self.days(line), [(day, "GFT") for day in tuesdays], line)
        self.assertEqual(self.days("every Friday GFT")[0], ("2027-01-01", "GFT"))
        for line in (
            "every GFT",
            "every day GFT",
            "Tuesday GFT",
            "every 2 weeks from 5-1 GFT",
            "every 2 weeks GFT",
        ):
            self.assertEqual([day for day in self.days(line) if day[0] != "2027-01-05"], [], line)

    def test_every_so_many_weeks_counts_from_a_date(self):
        line = "elke 2 weken vanaf 5-1-2027 GFT"
        self.assertEqual([day for day, _ in self.days(line)], ["2027-01-05", "2027-01-19", "2027-02-02"])
        # It goes on in the same weeks, also a year later; and not before it begins.
        self.assertEqual(self.days(line, date(2028, 1, 1))[0][0], "2028-01-04")
        self.assertEqual(self.days("every 4 weeks from 2-3-2027 Glass"), [("2027-03-02", "Glass")])

    def test_it_goes_together_with_single_dates(self):
        text = "every Tuesday GFT\n5-1 Paper\nnot a date"
        self.assertEqual(self.days(text)[:2], [("2027-01-05", "GFT", "Paper"), ("2027-01-12", "GFT")])


class DrawnTests(unittest.TestCase):
    TODAY = date(2026, 12, 31)

    def setUp(self):
        self.addCleanup(words.use_language, "en")

    def shown(self, template, **values):
        return drawn(dates, template, values, self.TODAY)

    def test_countdown(self):
        for until, count, expected in (
            ("2027-01-05", "nights", ["5", "more nights"]),
            ("2027-01-01", "nights", ["1", "more night"]),
            ("2027-01-10", "days", ["10", "more days"]),
            ("2026-12-31", "nights", ["Today!"]),
            ("2026-12-30", "nights", ["1", "day ago"]),
            ("5-1", "days", ["5", "more days"]),
        ):
            texts = self.shown("countdown", title="Trip", until=until, count=count)
            self.assertEqual(texts[:-1], ["Trip", *expected], until)
        self.assertEqual(self.shown("countdown", title="Trip", until=""), ["Trip", "Choose a date"])
        words.use_language("nl")
        self.assertIn("nachtjes slapen", self.shown("countdown", title="Reis", until="2027-01-05"))

    def test_birthdays_come_in_order_with_ages(self):
        people = "Noah 4-7-2020\nEmma 31-12-2018\nOma 1-1\nBaby 31-12-2026\nPiet"
        self.assertEqual(
            self.shown("birthdays", people=people),
            ["Birthdays"]
            + ["Emma is 8 today!", "Thu 31 Dec", "Baby", "Thu 31 Dec"]
            + [
                "Oma",
                "Tomorrow · Fri 1 Jan",
                "Noah turns 7",
                "In 185 days · Sun 4 Jul",
                "Piet",
                "Add a date",
            ],
        )

    def test_waste_says_when_to_put_it_out(self):
        events = "2026-12-30 Glass\n2027-01-01 Paper\n1-1 PMD\n2027-01-05 GFT"
        texts = self.shown("waste", title="Waste", events=events)
        self.assertEqual(texts, ["Put it out tonight", "Tomorrow", "Paper, PMD", "Tue 5 Jan  GFT"])
        self.assertEqual(self.shown("waste", events="2027-01-05 GFT")[:3], ["Waste", "GFT", "In 5 days"])
        self.assertEqual(self.shown("waste", events=""), ["Waste", "Nothing to put out"])

    def test_one_kind_of_waste_has_no_list(self):
        weekly = self.shown("waste", events="elke vrijdag GFT")
        self.assertEqual(weekly, ["Put it out tonight", "GFT", "Tomorrow", "Fri 1 Jan"])
        texts = self.shown("waste", events="every 2 weeks from 3-12-2026 Paper")
        self.assertEqual(texts, ["Put it out today", "Paper", "Today", "Thu 31 Dec", "Then Thu 14 Jan"])
        # With another kind on another day there is a list again.
        both = self.shown("waste", events="every Friday GFT\n5-1 Paper")
        self.assertEqual(both[:4], ["Put it out tonight", "Tomorrow", "GFT", "Tue 5 Jan  Paper"])

    def test_every_bin_fits_every_shape(self):
        for name in ("GFT", "Oud papier en karton", "PMD", "Glas", "Textiel", "Restafval", "Grofvuil"):
            for how in (
                {},
                {"portrait": True},
                {"resolution": 2},
                {"layout": (400, 150)},
                {"layout": (200, 300)},
            ):
                picture = create_template("waste", {"events": f"every Tuesday {name}"}, **how)
                inks = {colour for _, colour in picture.getcolors(1 << 20)}
                self.assertLessEqual({(0, 0, 0), (255, 255, 255)}, inks, (name, how))

    def test_waste_is_told_from_other_events(self):
        for name in ("Papier", "PMD", "GFT", "Restafval", "Garden waste", "Gelber Sack Verpackung", "Glas"):
            self.assertIsNotNone(bins.waste_ink(name), name)
        for name in ("Dentist", "Zwemles", "Vergadering"):
            self.assertIsNone(bins.waste_ink(name), name)

    def test_prices_name_the_cheapest_hours_in_a_row(self):
        prices = " ".join("0.1" if 12 <= hour < 15 else "0.5" if hour == 18 else "0.3" for hour in range(24))
        texts = self.shown("prices", prices=prices, day="2026-12-31", currency="€", cheap_hours="3")
        self.assertEqual(
            texts[:3],
            ["Electricity · Thu 31 Dec", "Cheapest 12:00–15:00 · €0.10", "Highest 18:00 · €0.50"],
        )
        quarters = " ".join("-0.05" if 52 <= n < 56 else "0.2" for n in range(96))
        texts = self.shown("prices", prices=quarters, day="2027-01-01", currency="€", cheap_hours="1")
        self.assertEqual(texts[:2], ["Electricity · Tomorrow", "Cheapest 13:00–14:00 · -€0.05"])
        self.assertEqual(self.shown("prices"), ["Electricity", "No prices yet"])

    @unittest.skipUnless(hasattr(clock, "tzset"), "needs a time zone of choice")
    def test_the_hours_are_right_on_a_day_the_clock_changes(self):
        with patch.dict(os.environ, {"TZ": "Europe/Amsterdam"}):
            clock.tzset()
            self.addCleanup(clock.tzset)
            spring = ["0.3"] * 23  # 29 March 2026 has no hour from 2 to 3
            spring[12] = "0.1"
            texts = self.shown("prices", prices=" ".join(spring), day="2026-03-29", cheap_hours="1")
            self.assertIn("Cheapest 13:00–14:00 · €0.10", texts)


class PriceSensorTests(unittest.TestCase):
    NOW = datetime(2026, 12, 31, 9).astimezone()

    def hours(self, start, key, price, *, days=1, first=0, value=lambda n: 0.1 + n / 100):
        midnight = datetime(2026, 12, 31).astimezone()
        moments = [midnight + timedelta(hours=n) for n in range(first, 24 * days)]
        return [{start: moment.isoformat(), price: value(n), key: 1} for n, moment in enumerate(moments)]

    def read(self, attributes, unit="EUR/kWh", now=None):
        attributes = {"unit_of_measurement": unit, **attributes}
        return day_prices({"attributes": attributes}, now or self.NOW)

    def test_the_lists_of_the_integrations_people_use(self):
        want = [round(0.1 + n / 100, 4) for n in range(24)]
        zonneplan = self.hours(
            "datetime", "tariff_group", "electricity_price", value=lambda n: 1000000 + 100000 * n
        )
        for name, attributes in {
            "nord pool": {"raw_today": self.hours("start", "end", "value"), "raw_tomorrow": []},
            "nord pool, plain": {"today": want, "tomorrow": []},
            "entso-e": {
                "prices_today": self.hours("time", "x", "price"),
                "prices": self.hours("time", "x", "price"),
            },
            "epex spot": {"data": self.hours("start_time", "end_time", "price_per_kwh")},
            "epex spot, euro": {"data": self.hours("start_time", "end_time", "eur_per_kwh")},
            "frank energie": {"prices": self.hours("from", "till", "price")},
            "zonneplan": {"forecast": zonneplan},
        }.items():
            found = self.read(attributes)
            self.assertIsNotNone(found, name)
            self.assertEqual((found["day"], found["currency"]), ("2026-12-31", "€"), name)
            self.assertEqual([float(price) for price in found["prices"].split()], want, name)

    def test_units_are_brought_to_the_price_of_a_kilowatt_hour(self):
        listed = {"raw_today": self.hours("start", "end", "value", value=lambda n: 25.0)}
        self.assertTrue(self.read(listed, "ct/kWh")["prices"].startswith("0.25 "))
        self.assertTrue(self.read(listed, "EUR/MWh")["prices"].startswith("0.025 "))
        self.assertEqual(self.read(listed, "SEK/kWh")["currency"], "SEK ")

    def test_from_the_evening_on_it_is_about_tomorrow(self):
        both = {"prices": self.hours("time", "x", "price", days=2)}
        evening = self.NOW.replace(hour=20)
        self.assertEqual(self.read(both)["day"], "2026-12-31")
        self.assertEqual(self.read(both, now=evening)["day"], "2027-01-01")
        today = {"prices": self.hours("time", "x", "price")}
        self.assertEqual(self.read(today, now=evening)["day"], "2026-12-31")

    def test_sensors_without_a_whole_day_are_left_out(self):
        for attributes in (
            {},
            {"prices": self.hours("time", "x", "price", first=8)},
            {"forecast": [{"datetime": "2026-12-31T00:00:00+01:00", "temperature": 3}] * 24},
            {"today": ["a"] * 24},
        ):
            self.assertIsNone(self.read(attributes))
        gas = {"prices": self.hours("from", "till", "price")}
        self.assertIsNone(self.read(gas, "€/m³"))
        self.assertIsNone(day_prices({"attributes": None}, self.NOW))


class LiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(
            data_dir=Path(folder.name),
            log_level="error",
            install_integration=False,
            supervisor_token="token",
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))

    def item(self, template, refresh=None, **values):
        data = {"name": "Item", "template_id": template, "values": json.dumps(values)}
        if refresh:
            data["source_refresh"] = json.dumps({"enabled": True, "interval_minutes": 1440, **refresh})
        reply = self.client.post("/api/designs/template", data=data)
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["id"]

    def saved(self, item):
        return json.loads((self.settings.data_dir / "designs" / item / "design.json").read_text())

    def test_a_countdown_changes_when_a_new_day_begins(self):
        now = datetime.now().astimezone()
        countdown = self.item("countdown", title="Trip", until=(now + timedelta(days=9)).date().isoformat())
        note = self.item("text", text="Hello")
        before = {item: self.saved(item)["updated_at"] for item in (countdown, note)}
        asyncio.run(_refresh_dynamic_designs(self.settings, now))
        self.assertEqual(self.saved(countdown)["updated_at"], before[countdown])
        asyncio.run(_refresh_dynamic_designs(self.settings, now + timedelta(days=1)))
        self.assertNotEqual(self.saved(countdown)["updated_at"], before[countdown])
        self.assertEqual(self.saved(note)["updated_at"], before[note])
        self.assertEqual(self.saved(countdown)["config"]["title"], "Trip")

    def test_waste_comes_from_a_calendar_and_leaves_other_events_out(self):
        asked, now = [], datetime.now().astimezone()
        day = lambda n: (now + timedelta(days=n)).date().isoformat()  # noqa: E731

        async def calendar(settings, endpoint, query=None):
            asked.append((endpoint, query))
            return [
                {"start": {"date": day(2)}, "summary": "Papier"},
                {"start": {"date": day(20)}, "summary": "GFT"},
                {"start": {"dateTime": f"{day(1)}T09:00:00+00:00"}, "summary": "Dentist"},
            ]

        item = self.item("waste", {"calendar_entity": "calendar.waste"}, source="Home Assistant calendar")
        with patch.object(ha_client, "_ha_api_get", calendar):
            asyncio.run(_refresh_dynamic_designs(self.settings, now + timedelta(seconds=1)))
            self.assertEqual(self.saved(item)["config"]["events"], f"{day(2)} Papier\n{day(20)} GFT")
            (endpoint, query) = asked[0]
            self.assertEqual(endpoint, "calendars/calendar.waste")
            start, end = (datetime.fromisoformat(query[key]) for key in ("start", "end"))
            self.assertEqual((end - start).days, 35)
            # It is asked again when a new day begins, though its interval is not over.
            soon = (now + timedelta(days=1)).replace(hour=0, minute=1)
            asyncio.run(_refresh_dynamic_designs(self.settings, soon))
            self.assertEqual(len(asked), 2)
            asyncio.run(_refresh_dynamic_designs(self.settings, soon + timedelta(minutes=5)))
            self.assertEqual(len(asked), 2)

    def test_prices_are_read_and_a_sensor_without_them_is_refused(self):
        midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        listed = [
            {"start": (midnight + timedelta(hours=n)).astimezone(timezone.utc).isoformat(), "value": 0.2}
            for n in range(48)
        ]
        states = {"sensor.prices": {"raw_today": listed}, "sensor.kitchen": {}}

        async def state(settings, endpoint, query=None):
            entity = endpoint.split("/")[1]
            return {"entity_id": entity, "state": "0.2", "attributes": states[entity]}

        def fill(entity):
            body = {"template_id": "prices", "values": {}, "refresh": {"sensor_entity": entity}}
            return self.client.post("/api/home-assistant/fill", json=body)

        with patch.object(ha_client, "_ha_api_get", state):
            filled = fill("sensor.prices")
            self.assertEqual(filled.status_code, 200, filled.text)
            self.assertGreaterEqual(len(filled.json()["prices"].split()), 23)
            self.assertEqual(filled.json()["entity_id"], "sensor.prices")
            self.assertEqual(fill("sensor.kitchen").status_code, 422)


if __name__ == "__main__":
    unittest.main()
