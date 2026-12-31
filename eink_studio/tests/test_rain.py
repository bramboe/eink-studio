"""The rain of the next two hours. Buienradar itself is never asked here."""

import asyncio
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from email.message import Message
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from fastapi.testclient import TestClient

from eink_studio import rain
from eink_studio.config import Settings
from eink_studio.main import create_app
from eink_studio.refresh import _refresh_dynamic_designs
from eink_studio.render import words
from eink_studio.render.rain import rain_lines, rain_steps
from eink_studio.render.templates import WEATHER_DESIGNS, create_template

NOON = datetime(2026, 12, 31, 12, 0)


def answer(values, start=NOON + timedelta(hours=1)):
    """What Buienradar sends: a line per five minutes, 0 to 255 and a time."""
    values = list(values) + [0] * (24 - len(values))
    return "\n".join(f"{v:03}|{start + timedelta(minutes=5 * i):%H:%M}" for i, v in enumerate(values))


def steps(*amounts):
    amounts = [*amounts, *[0] * (24 - len(amounts))]
    return [(f"{13 + i // 12}:{i % 12 * 5:02}", mm) for i, mm in enumerate(amounts)]


class ReadingTests(unittest.TestCase):
    def test_what_buienradar_sends_becomes_mm_per_hour(self):
        lines = rain.rain_text(answer([0, 77, 109, 141, 76])).splitlines()
        self.assertEqual(len(lines), 24)
        self.assertEqual([line.split("|")[1] for line in lines[:5]], ["0.0", "0.1", "1.0", "10.0", "0.0"])
        self.assertEqual((lines[0], lines[-1]), ("13:00|0.0", "14:55|0.0"))
        around_midnight = rain.rain_text(answer([109] * 24, NOON.replace(hour=23, minute=5))).splitlines()
        self.assertEqual((around_midnight[0], around_midnight[-1]), ("23:05|1.0", "01:00|1.0"))

    def test_a_dry_spell_stays_the_same_text(self):
        later = answer([0], NOON + timedelta(minutes=45))
        self.assertEqual(rain.rain_text(answer([0, 76])), rain.DRY)
        self.assertEqual(rain.rain_text(later), rain.DRY)

    def test_an_unusable_answer_is_not_dry_weather(self):
        for text in ("", "<html>busy</html>", "Not found", "12|99:99"):
            with self.assertRaises(rain.RainError, msg=text):
                rain.rain_text(text)

    def test_a_place_as_maps_give_it_and_no_more_precise_than_a_kilometre(self):
        for text in ("52.10123, 5.18456", "52,10123; 5,18456", " 52.10123 5.18456 ", "52,10123, 5,18456"):
            self.assertEqual(rain.parse_place(text), (52.1, 5.18), text)
        for text in ("", None, "Utrecht", "52.1", "95, 5", "52.1, 5.1, 3", "N 52° 6' 4\""):
            with self.assertRaises(rain.RainError, msg=str(text)):
                rain.parse_place(text)

    def test_only_the_rounded_place_goes_out(self):
        asked = []

        def opened(request, timeout):
            asked.append(request.full_url)
            return io.BytesIO(answer([77]).encode())

        with patch.object(rain._OPENER, "open", side_effect=opened):
            rain.fetch(rain.rounded(52.101234, 5.184567))
        self.assertEqual(asked, ["https://gps.buienradar.nl/getrr.php?lat=52.10&lon=5.18"])

    def test_the_place_does_not_follow_a_redirect_to_someone_else(self):
        handler, request = rain._WithinBuienradar(), Request("https://gps.buienradar.nl/getrr.php")
        within = "https://gadgets.buienradar.nl/data/raintext/?lat=52.10&lon=5.18"
        self.assertEqual(handler.redirect_request(request, None, 301, "", Message(), within).full_url, within)
        for url in (
            "https://example.com/",
            "http://gps.buienradar.nl/",
            "https://buienradar.nl.example.com/",
        ):
            self.assertIsNone(handler.redirect_request(request, None, 301, "", Message(), url), url)

    def test_trouble_in_words(self):
        for error, text in (
            (HTTPError("", 404, "", Message(), None), "covers the Netherlands and Belgium"),
            (HTTPError("", 503, "", Message(), None), "answered with an error (503)"),
            (URLError("down"), "cannot be reached"),
        ):
            with patch.object(rain._OPENER, "open", side_effect=error):
                with self.assertRaises(rain.RainError) as caught:
                    rain.fetch((52.1, 5.18))
            self.assertIn(text, str(caught.exception))


class DrawingTests(unittest.TestCase):
    def tearDown(self):
        words.use_language("en")

    def test_when_it_rains(self):
        said = {
            ("Rain from 13:05 to 13:20", "Moderate, most around 13:10"): steps(0, 1, 3, 2),
            ("Rain until 13:10", "Heavy, most around 13:00"): steps(12, 4),
            ("Rain for the next two hours", "Light, most around 13:00"): steps(*[1] * 24),
            ("Rain from 14:30", "Light, most around 14:30"): steps(*[0] * 18, *[1] * 6),
            ("Rain from 13:05 to 13:10", "Again from 13:30"): steps(0, 1, 0, 0, 0, 0, 2, 2),
            ("Rain from 13:05 to 13:25", "Light, most around 13:20"): steps(0, 1, 0, 0, 2),  # one shower
            ("No rain in the next two hours",): [],
        }
        for lines, given in said.items():
            self.assertEqual(rain_lines(given), list(lines))
        self.assertEqual(rain_lines(steps(0, 1), snow=True)[0], "Snow from 13:05 to 13:10")
        words.use_language("nl")
        self.assertEqual(
            rain_lines(steps(0, 1, 3, 2)), ["Regen van 13:05 tot 13:20", "Matig, het meest rond 13:10"]
        )
        self.assertEqual(rain_lines([]), ["Geen regen in de komende twee uur"])

    def test_it_draws_in_every_design_and_size(self):
        shower = "\n".join(f"{when}|{mm}" for when, mm in steps(0, 0.1, 2.5, 10, 60, 3))
        self.assertEqual(len(rain_steps(shower)), 24)
        self.assertEqual(rain_steps("dry") + rain_steps("") + rain_steps("13:00|0.0") + rain_steps("a|b"), [])
        for design in WEATHER_DESIGNS:
            for text in (shower, "dry", "", "13:00|1.0", "x|1"):
                for size in ((400, 300), (300, 400), (160, 300), (400, 120), (300, 160), (133, 300)):
                    values = {**design["values"], "period": rain.PERIOD, "rain": text}
                    for now in ({}, {"condition": "hail", "temperature": "-12°", "gust": "95"}):
                        image = create_template("weather", {**values, **now}, layout=size)
                        self.assertEqual(image.size, size)
        large = create_template("weather", {**values, "rain": shower}, resolution=4, portrait=True)
        self.assertEqual(large.size, (1200, 1600))

    def test_heavy_rain_is_red_and_dry_weather_has_no_chart(self):
        def red(text):
            values = {**WEATHER_DESIGNS[0]["values"], "period": rain.PERIOD, "rain": text}
            image = create_template("weather", values)
            return sum(count for count, colour in image.getcolors(1 << 20) if colour == (255, 0, 0))

        # A bar, and the header: it warns too.
        self.assertGreater(red("13:00|0.0\n13:05|20.0"), 400 * 40)
        self.assertEqual(red("13:00|0.0\n13:05|9.0"), 0)
        self.assertEqual(red("dry"), 0)


class Base(unittest.TestCase):
    token = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(
            data_dir=Path(self.temp.name),
            log_level="error",
            install_integration=False,
            supervisor_token=self.token,
            ha_config_dir=None,
        )
        installer = patch("eink_studio.main.ensure_integration")
        installer.start()
        self.addCleanup(installer.stop)
        self.sky, self.asked = [0, 109, 120], []

        def fetched(place):
            self.asked.append(place)
            if isinstance(self.sky, Exception):
                raise self.sky
            return answer(self.sky)

        radar = patch("eink_studio.rain.fetch", side_effect=fetched)
        radar.start()
        self.addCleanup(radar.stop)
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def fill(self, period, refresh):
        body = {"template_id": "weather", "values": {"period": period}, "refresh": refresh}
        return self.client.post("/api/home-assistant/fill", json=body)

    def save(self, values, refresh):
        data = {"name": "Rain", "template_id": "weather", "values": json.dumps(values)}
        return self.client.post("/api/designs/template", data={**data, "source_refresh": json.dumps(refresh)})


class HomeAssistantTests(Base):
    token = "test"

    def ask(self, period, refresh):
        self.read = []
        day = {"datetime": datetime.now().astimezone().isoformat(), "condition": "hail", "temperature": 6}
        self.forecasts = AsyncMock(return_value={"weather.home": {"forecast": [day]}})

        async def get(settings, endpoint, params=None):
            self.read.append(endpoint)
            if endpoint == "config":
                return {"latitude": 52.101234, "longitude": 5.184567}
            attributes = {"friendly_name": "Home", "temperature": 5.2, "supported_features": 1}
            return {"state": "hail", "attributes": {**attributes, "wind_gust_speed": 84}}

        with (
            patch("eink_studio.ha_client._ha_api_get", side_effect=get),
            patch("eink_studio.ha_client._ha_api_post", new=self.forecasts),
        ):
            return self.fill(period, refresh)

    def test_the_place_is_the_home_of_home_assistant(self):
        """Also with a weather service that has no forecast per hour: only the weather now comes from it."""
        response = self.ask("2 hours", {"weather_entity": "weather.home"})
        self.assertEqual(response.status_code, 200, response.text)
        filled = response.json()
        self.assertEqual(self.asked, [(52.1, 5.18)])
        self.assertEqual((filled["condition"], filled["temperature"], filled["gust"]), ("hail", "5°", "85"))
        self.assertEqual((filled["forecast"], len(rain_steps(filled["rain"]))), ("", 24))
        self.forecasts.assert_not_called()

    def test_it_works_without_a_weather_service(self):
        filled = self.ask("2 hours", {"rain": True}).json()
        self.assertEqual((self.read, len(rain_steps(filled["rain"]))), (["config"], 24))

    def test_other_periods_never_send_the_place(self):
        filled = self.ask("week", {"weather_entity": "weather.home"}).json()
        self.assertEqual((filled["forecast"], filled["rain"]), ("Today|hail|6°||", ""))
        self.assertEqual(self.asked, [])
        self.assertNotIn("config", self.read)

    def test_the_location_is_not_typed_here(self):
        response = self.client.post("/api/sources/rain/connect", json={"location": "52.1, 5.18"})
        self.assertEqual(response.status_code, 409)


class StandaloneTests(Base):
    def test_the_location_is_typed_once(self):
        self.assertEqual(self.client.get("/api/sources/rain/status").json(), {"connected": False})
        missing = self.fill("2 hours", {"rain": True})
        self.assertEqual((missing.status_code, self.asked), (502, []))
        self.assertIn("No location", missing.json()["detail"])
        self.assertEqual(
            self.client.post("/api/sources/rain/connect", json={"location": "home"}).status_code, 422
        )
        saved = self.client.post("/api/sources/rain/connect", json={"location": "52.101234, 5.184567"})
        self.assertEqual(saved.json(), {"connected": True, "location": "52.1, 5.18"})
        self.assertNotIn("1234", (self.settings.data_dir / "rain-location.json").read_text())
        self.assertEqual(self.client.get("/api/sources/rain/status").json(), saved.json())
        filled = self.fill("2 hours", {"rain": True}).json()
        self.assertEqual(len(rain_steps(filled["rain"])), 24)
        self.assertEqual(self.client.delete("/api/sources/rain").status_code, 204)
        self.assertFalse(self.client.get("/api/sources/rain/status").json()["connected"])

    def test_a_place_that_buienradar_does_not_cover_is_not_saved(self):
        self.sky = rain.RainError("Buienradar covers the Netherlands and Belgium, not this location")
        response = self.client.post("/api/sources/rain/connect", json={"location": "40.71, -74.01"})
        self.assertEqual(response.status_code, 422)
        self.assertIn("Netherlands and Belgium", response.json()["detail"])
        self.assertFalse(self.client.get("/api/sources/rain/status").json()["connected"])

    def test_only_weather_follows_the_rain(self):
        refresh = {"enabled": True, "interval_minutes": 15, "rain": True}
        data = {"name": "A", "template_id": "agenda", "values": "{}", "source_refresh": json.dumps(refresh)}
        self.assertEqual(self.client.post("/api/designs/template", data=data).status_code, 422)
        self.assertEqual(self.save({"period": "2 hours"}, {**refresh, "rain": "yes"}).status_code, 422)

    def test_the_screen_follows_the_rain_and_rests_while_it_is_dry(self):
        rain.save_place(self.settings.data_dir, (52.1, 5.18))
        saved = self.save(
            {**WEATHER_DESIGNS[0]["values"], "period": "2 hours"},
            {"enabled": True, "interval_minutes": 15, "rain": True},
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertTrue(saved.json()["source_refresh"]["rain"])
        item = f"/api/designs/{saved.json()['id']}"
        self.client.post("/api/devices/simulator/show", json={"design_id": saved.json()["id"]})
        # One day, so that a new date does not draw the item again.
        start = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)

        def after(minutes):
            asyncio.run(_refresh_dynamic_designs(self.settings, start + timedelta(minutes=minutes)))
            changed = next(d for d in self.client.get("/api/designs").json() if d["id"] == saved.json()["id"])
            return self.client.get("/api/devices/simulator/frame").content, changed["updated_at"]

        self.sky = [0]
        dry = after(0)
        self.assertEqual(after(16), dry)  # asked again, nothing drawn
        self.assertEqual(len(self.asked), 2)
        self.sky = [0, 109, 141]
        wet = after(32)
        self.assertNotEqual(wet[0], dry[0])
        self.assertEqual(self.client.get(f"{item}/frame").content, wet[0])
        self.sky = rain.RainError("Buienradar cannot be reached")
        self.assertEqual(after(48)[0], wet[0])  # the last picture stays
        listed = next(d for d in self.client.get("/api/designs").json() if d["id"] == saved.json()["id"])
        self.assertEqual(listed["source_refresh_error"], "Buienradar cannot be reached")


if __name__ == "__main__":
    unittest.main()
