"""Home Assistant sources: sensor list, filling items from a picked entity, display values."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.ha_client import _sensor_display
from eink_studio.main import create_app  # noqa: E402


def _state(entity_id, state, name, unit=None, device_class=None):
    attrs = {"friendly_name": name}
    if unit:
        attrs["unit_of_measurement"] = unit
    if device_class:
        attrs["device_class"] = device_class
    return {"entity_id": entity_id, "state": state, "attributes": attrs}


STATES = [
    _state("sensor.uptime", "2026-12-01T08:00:00+00:00", "Uptime", device_class="timestamp"),
    _state("sensor.window_temperature", "19", "Bedroom window temperature", "°C", "temperature"),
    _state("sensor.outside", "6.37", "Outside", "°C", "temperature"),
    _state("sensor.broken", "unavailable", "Broken"),
    _state("binary_sensor.leak", "on", "Leak", device_class="moisture"),
    _state("binary_sensor.door", "on", "Front door", device_class="door"),
    _state("todo.shopping_list", "2", "Shopping"),
]


async def _fake_get(settings, endpoint, query=None):
    if endpoint == "states":
        return STATES
    entity_id = endpoint.split("/", 1)[1]
    return next(item for item in STATES if item["entity_id"] == entity_id)


class SensorDisplayTests(unittest.TestCase):
    def test_numbers_are_rounded_to_one_decimal(self):
        self.assertEqual(_sensor_display(STATES[2])["value"], "6.4")
        self.assertEqual(_sensor_display(_state("sensor.co2", "1120", "CO2", "ppm"))["value"], "1120")

    def test_binary_sensors_use_words_and_alert_on_problems(self):
        leak, door = _sensor_display(STATES[4]), _sensor_display(STATES[5])
        self.assertEqual((leak["value"], leak["alert"]), ("Wet", True))
        self.assertEqual((door["value"], door["alert"]), ("Open", False))

    def test_unavailable_shows_a_dash(self):
        self.assertEqual(_sensor_display(STATES[3])["value"], "—")


class HaSourceApiTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token="test",
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(settings))
        self.patches = [
            patch("eink_studio.main.ensure_integration"),
            patch("eink_studio.ha_client._ha_api_get", side_effect=_fake_get),
            patch("eink_studio.ha_client._ha_template", AsyncMock(return_value="sensor.outside\tGarden\n")),
            patch(
                "eink_studio.ha_client._ha_api_post",
                AsyncMock(
                    return_value={
                        "service_response": {
                            "todo.shopping_list": {
                                "items": [
                                    {"summary": "Milk", "status": "needs_action"},
                                    {"summary": "Old", "status": "completed"},
                                ]
                            }
                        }
                    }
                ),
            ),
        ]
        for item in self.patches:
            item.start()
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for item in self.patches:
            item.stop()
        self.tempdir.cleanup()

    def test_sensor_list_puts_useful_sensors_first_and_broken_last(self):
        sensors = self.client.get("/api/home-assistant/sensors").json()
        self.assertEqual(sensors[0]["entity_id"], "sensor.outside")
        self.assertEqual(sensors[0]["area"], "Garden")
        names = [item["entity_id"] for item in sensors]
        self.assertLess(names.index("sensor.outside"), names.index("sensor.window_temperature"))
        self.assertEqual(sensors[-1]["entity_id"], "sensor.broken")
        self.assertNotIn("todo.shopping_list", [item["entity_id"] for item in sensors])

    def test_fill_sensor_sets_title_value_and_area(self):
        values = self.client.post(
            "/api/home-assistant/fill",
            json={
                "template_id": "sensor",
                "values": {"friendly_name": "Temperature", "alert": "auto"},
                "refresh": {"sensor_entity": "sensor.outside"},
            },
        ).json()
        self.assertEqual(
            (values["friendly_name"], values["value"], values["unit"], values["subline"]),
            ("Outside", "6.4", "°C", "Garden"),
        )

    def test_fill_binary_sensor_marks_alert(self):
        values = self.client.post(
            "/api/home-assistant/fill",
            json={"template_id": "sensor", "values": {}, "refresh": {"sensor_entity": "binary_sensor.leak"}},
        ).json()
        self.assertEqual((values["value"], values["alert_active"]), ("Wet", "true"))

    def test_fill_reminders_skips_completed_items(self):
        values = self.client.post(
            "/api/home-assistant/fill",
            json={"template_id": "reminders", "values": {}, "refresh": {"todo_entity": "todo.shopping_list"}},
        ).json()
        self.assertEqual((values["list"], values["items"]), ("Shopping", "Milk"))

    def test_auto_alert_preview_renders(self):
        response = self.client.post(
            "/api/templates/sensor/preview",
            data={"values": '{"value": "Wet", "alert": "auto", "alert_active": "true"}'},
        )
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()


class ShortTitleAndFitTests(unittest.TestCase):
    def test_short_title_drops_brand_and_room(self):
        from eink_studio.ha_client import _short_sensor_name

        self.assertEqual(
            _short_sensor_name(
                "Aqara - Temperature - Attic - Bedroom Temperature", "Attic Bedroom", "temperature"
            ),
            "Temperature",
        )
        self.assertEqual(
            _short_sensor_name(
                "IKEA - Climate - 1st Floor - Louise's Room Temperature", "Hugo & Louise Room", "temperature"
            ),
            "Temperature",
        )
        self.assertEqual(_short_sensor_name("Kitchen", "Kitchen", "humidity"), "Humidity")
        self.assertEqual(_short_sensor_name("Voordeur", "Hal", "door"), "Voordeur")

    def test_fit_keeps_long_text_inside_its_box(self):
        from PIL import Image, ImageDraw
        from eink_studio.render.templates import _fit

        draw = ImageDraw.Draw(Image.new("RGB", (400, 300), (255, 255, 255)))
        bottom = _fit(draw, "word " * 200, (20, 20, 380, 80), size=24, min_size=14, max_lines=2)
        self.assertLessEqual(bottom, 80 + 14)
        image = Image.new("RGB", (400, 300), (255, 255, 255))
        _fit(ImageDraw.Draw(image), "x" * 300, (20, 20, 120, 50), size=24, min_size=14)
        from PIL import ImageOps

        self.assertIsNone(ImageOps.invert(image.crop((121, 0, 400, 300))).getbbox())


class ColourChoiceTests(unittest.TestCase):
    def test_any_panel_colour_pair_is_allowed(self):
        from eink_studio.render.templates import create_template

        image = create_template("text", {"text": "Hi", "colour_scheme": "yellow-yellow"})
        self.assertEqual(image.getpixel((5, 5)), (255, 255, 0))
        self.assertEqual(set(image.getdata()), {(255, 255, 0)})

    def test_header_text_is_readable_by_default(self):
        from eink_studio.render.templates import _text_on

        self.assertEqual(_text_on((255, 255, 0)), (0, 0, 0))
        self.assertEqual(_text_on((255, 0, 0)), (255, 255, 255))
        self.assertEqual(_text_on((255, 255, 0), "yellow"), (255, 255, 0))


class CacheBustingTests(unittest.TestCase):
    def test_index_links_versioned_assets_and_is_not_cached(self):
        from eink_studio import __version__

        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(
                data_dir=Path(folder),
                log_level="error",
                install_integration=False,
                supervisor_token=None,
                ha_config_dir=None,
            )
            with TestClient(create_app(settings)) as client:
                page = client.get("/")
                self.assertIn(f"ui/app.js?v={__version__}", page.text)
                self.assertEqual(page.headers["cache-control"], "no-cache")
                self.assertEqual(
                    client.get(f"/ui/app.js?v={__version__}").headers["cache-control"], "no-cache"
                )
