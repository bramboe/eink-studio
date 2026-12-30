"""Weather items and two items on one screen."""

import asyncio
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from fastapi.testclient import TestClient
from PIL import Image

from eink_studio.config import Settings
from eink_studio.main import create_app
from eink_studio.panels import PANELS, combo_image
from eink_studio.refresh import _refresh_dynamic_designs
from eink_studio.render import PALETTE
from eink_studio.render.templates import WEATHER_DESIGNS, create_template
from eink_studio.render.weather import summary


def _forecast(kind):
    now = datetime.now().astimezone().replace(minute=0, second=0, microsecond=0)
    if kind == "daily":
        return [
            {
                "datetime": (now + timedelta(days=i)).isoformat(),
                "condition": "rainy",
                "temperature": 9 + i,
                "templow": 2,
                "precipitation": 1.25,
            }
            for i in range(9)
        ]
    return [
        {
            "datetime": (now + timedelta(hours=i)).isoformat(),
            "condition": "cloudy",
            "temperature": 9.4,
            "precipitation": 0.5,
        }
        for i in range(48)
    ]


class Base(unittest.TestCase):
    token = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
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
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def make(self, name, template, values):
        response = self.client.post(
            "/api/designs/template",
            data={"name": name, "template_id": template, "values": json.dumps(values)},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]


class WeatherTests(Base):
    token = "test"

    def fill(self, period, features=3):
        async def get(settings, endpoint, params=None):
            attributes = {"friendly_name": "Home", "temperature": 9.3, "supported_features": features}
            return {"state": "cloudy", "attributes": attributes}

        async def post(settings, endpoint, payload, **kwargs):
            self.assertEqual(endpoint, "services/weather/get_forecasts")
            return {"service_response": {"weather.home": {"forecast": _forecast(payload["type"])}}}

        with (
            patch("eink_studio.ha_client._ha_api_get", side_effect=get),
            patch("eink_studio.ha_client._ha_api_post", new=AsyncMock(side_effect=post)),
        ):
            return self.client.post(
                "/api/home-assistant/fill",
                json={
                    "template_id": "weather",
                    "values": {"period": period},
                    "refresh": {"weather_entity": "weather.home"},
                },
            )

    def test_each_period_has_its_own_steps(self):
        hours = self.fill("3 hours").json()
        self.assertEqual(hours["temperature"], "9°")
        self.assertEqual(hours["location"], "Home")
        rows = [line.split("|") for line in hours["forecast"].splitlines()]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][1:], ["cloudy", "9°", "", "0.5 mm"])
        day = self.fill("day").json()["forecast"].splitlines()
        self.assertEqual(len(day), 8)
        self.assertTrue(day[0].endswith("|1.5 mm"))  # the rain of all three hours
        week = self.fill("week").json()["forecast"].splitlines()
        self.assertEqual(len(week), 7)
        self.assertEqual(week[0], "Today|rainy|9°|2°|1.2 mm")

    def test_the_screen_keeps_following_the_weather(self):
        weather = {"state": "sunny", "attributes": {"temperature": 20, "supported_features": 3}}
        steps = _forecast("hourly")
        answer = {"service_response": {"weather.home": {"forecast": steps}}}
        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Weather",
                "template_id": "weather",
                "values": json.dumps({**WEATHER_DESIGNS[0]["values"], "period": "day"}),
                "source_refresh": json.dumps(
                    {"enabled": True, "interval_minutes": 60, "weather_entity": "weather.home"}
                ),
            },
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        self.client.post("/api/devices/simulator/show", json={"design_id": saved.json()["id"]})
        now = datetime.now().astimezone()

        def screen_after(hours):
            with (
                patch("eink_studio.ha_client._ha_api_get", new=AsyncMock(return_value=weather)),
                patch("eink_studio.ha_client._ha_api_post", new=AsyncMock(return_value=answer)),
            ):
                asyncio.run(_refresh_dynamic_designs(self.settings, now + timedelta(hours=hours)))
            return self.client.get("/api/devices/simulator/frame").content

        sunny = screen_after(0)
        weather["state"], steps[4]["temperature"] = "rainy", 14
        self.assertEqual(screen_after(0.5), sunny)  # not due yet
        rainy = screen_after(1.1)
        self.assertNotEqual(rainy, sunny)
        steps[7]["condition"] = "snowy"
        self.assertNotEqual(screen_after(2.2), rainy)

    def test_a_service_without_hours_says_so(self):
        response = self.fill("day", features=1)
        self.assertEqual(response.status_code, 422)
        self.assertIn("no hourly forecast", response.json()["detail"])

    def test_every_sky_draws_in_every_size(self):
        skies = "sunny clear-night partlycloudy cloudy rainy pouring snowy snowy-rainy hail lightning"
        skies += " lightning-rainy fog windy exceptional something-new"
        for size in ((400, 300), (300, 400), (160, 300), (400, 120), (300, 160)):
            for count in (0, 3, 7, 8):
                rows = [f"12:00|{sky}|9°|2°|40%" for sky in skies.split()[:count]]
                for scale in (1, 4):
                    image = create_template(
                        "weather", {"forecast": "\n".join(rows)}, layout=size, resolution=scale
                    )
                    self.assertEqual(image.size, (size[0] * scale, size[1] * scale))

    def test_every_design_draws_every_period_in_every_size(self):
        day = "\n".join(f"{hour:02}:00|rainy|{hour}°||1.0 mm" for hour in range(0, 24, 3))
        week = "\n".join(f"{name}|sunny|-1°|-12°|100%" for name in "Today Thu Fri Sat Sun Mon Tue".split())
        forecasts = (day, week, "\n".join(day.splitlines()[:3]), "12:00|sunny|||", "12:00|sunny|9°||", "")
        skies = ("sunny", "clear-night", "rainy", "lightning", "exceptional", "snowy", "")
        for design in WEATHER_DESIGNS:
            for forecast in forecasts:
                for size in ((400, 300), (300, 400), (160, 300), (400, 120)):
                    values = {**design["values"], "forecast": forecast, "condition": "sunny"}
                    self.assertEqual(create_template("weather", values, layout=size).size, size)
            for sky in skies:
                values = {**design["values"], "forecast": day, "condition": sky, "temperature": "-12°"}
                image = create_template("weather", values, stale_since="2026-12-23T12:00:00+00:00")
                self.assertEqual(image.size, (400, 300))
                large = create_template("weather", values, resolution=4, portrait=True)
                self.assertEqual(large.size, (1200, 1600))

    def test_an_item_from_before_the_designs_keeps_its_layout(self):
        values = {"forecast": "12:00|sunny|9°||\n15:00|rainy|8°||1.0 mm", "condition": "sunny"}
        classic = create_template("weather", {**values, "design": "classic"})
        self.assertEqual(create_template("weather", values).tobytes(), classic.tobytes())
        self.assertNotEqual(
            create_template("weather", {**values, "design": "poster"}).tobytes(), classic.tobytes()
        )

    def test_the_header_follows_the_weather_and_the_text_stays_readable(self):
        def corner(sky):
            values = {**WEATHER_DESIGNS[0]["values"], "forecast": "12:00|sunny|9°||", "condition": sky}
            return create_template("weather", values).getpixel((2, 2))

        self.assertEqual(len({corner(sky) for sky in ("sunny", "rainy", "lightning", "snowy")}), 4)

    def test_the_poster_says_what_matters(self):
        rows = [["12:00", "cloudy", "9°", "", ""], ["15:00", "rainy", "11°", "", "0.4 mm"]]
        self.assertEqual(summary(rows), ["Rain around 15:00", "Warmest 11° around 15:00"])
        self.assertEqual(summary(rows[:1]), ["No rain expected"])
        week = [["Today", "rainy", "9°", "1°", "20%"], ["Fri", "snowy", "1°", "-4°", "80%"]]
        self.assertEqual(summary(week), ["Snow on Fri", "Warmest 9° today"])


class ComboTests(Base):
    def setUp(self):
        super().setUp()
        self.note = self.make("Note", "text", {"text": "Hello"})
        self.list = self.make("List", "reminders", {"list": "Shop", "items": "Milk"})
        self.combo = self.make("Both", "combo", {"first": self.note, "second": self.list})

    def frame(self):
        return self.client.get(f"/api/designs/{self.combo}/frame").content

    def test_it_changes_with_its_items_also_on_a_screen(self):
        assigned = self.client.post(
            "/api/devices/assign",
            json={"device_ids": ["simulator"], "assignment": {"type": "item", "item_id": self.combo}},
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)
        before = self.frame()
        self.assertEqual(self.client.get("/api/devices/simulator/frame").content, before)
        changed = self.client.put(f"/api/designs/{self.note}", json={"config": {"text": "Goodbye"}})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertNotEqual(self.frame(), before)
        self.assertEqual(self.client.get("/api/devices/simulator/frame").content, self.frame())

    def test_a_combination_goes_with_its_item(self):
        """Also where the combination is used: a playlist with only that is removed too."""
        only = self.client.post("/api/playlists", json={"name": "Only", "design_ids": [self.combo]})
        both = self.client.post("/api/playlists", json={"name": "Two", "design_ids": [self.combo, self.list]})
        self.assertEqual((only.status_code, both.status_code), (201, 201), only.text + both.text)
        self.assertEqual(self.client.delete(f"/api/designs/{self.note}").status_code, 204)
        self.assertEqual([item["id"] for item in self.client.get("/api/designs").json()], [self.list])
        left = [(p["name"], p["design_ids"]) for p in self.client.get("/api/playlists").json()]
        self.assertEqual(left, [("Two", [self.list])])

    def test_only_two_existing_plain_items(self):
        for first in ("", "../secret", "0" * 32, self.combo):
            response = self.client.post(
                "/api/designs/template",
                data={
                    "name": "Bad",
                    "template_id": "combo",
                    "values": json.dumps({"first": first, "second": self.list}),
                },
            )
            self.assertEqual(response.status_code, 422, first)

    def test_a_photo_beside_text_keeps_pure_inks(self):
        buffer = io.BytesIO()
        Image.linear_gradient("L").resize((800, 600)).convert("RGB").save(buffer, format="PNG")
        photo = self.client.post("/api/designs", files={"file": ("p.png", buffer.getvalue(), "image/png")})
        values = {"first": photo.json()["id"], "second": self.note, "layout": "stacked", "split": "first"}
        root = self.settings.data_dir / "designs"
        for style in ("classic", "better"):
            self.client.put(f"/api/designs/{values['first']}", json={"colour_style": style})
            image = combo_image(root, values, PANELS["picpak_42"])
            self.assertEqual(image.size, (400, 300))
            self.assertLessEqual({colour for _, colour in image.getcolors()}, set(PALETTE))
        portrait = combo_image(root, values, PANELS["spectra6_133"], True)
        self.assertEqual(portrait.size, (1200, 1600))


if __name__ == "__main__":
    unittest.main()
