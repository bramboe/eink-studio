"""Weather items and two items on one screen."""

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
from eink_studio.render import PALETTE
from eink_studio.render.templates import create_template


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

    def test_an_item_in_use_is_not_deleted(self):
        refused = self.client.delete(f"/api/designs/{self.note}")
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Both", refused.json()["detail"])
        self.assertEqual(self.client.delete(f"/api/designs/{self.combo}").status_code, 204)
        self.assertEqual(self.client.delete(f"/api/designs/{self.note}").status_code, 204)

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
