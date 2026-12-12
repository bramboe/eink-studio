"""The code on a screen without content, and the address it leads to."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.devices import update_device  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.start_screen import clean_address, screen_link  # noqa: E402

ADDRESS = "http://home.example:8123/eink"


class StartScreenTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token="test",
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))
        self.id = self.client.post("/api/devices", json={"name": "Hall"}).json()["id"]

    def tearDown(self):
        self.tempdir.cleanup()

    def screen(self):
        return next(d for d in self.client.get("/api/devices").json() if d["id"] == self.id)

    def know(self, url=ADDRESS):
        return self.client.put("/api/settings/app-address", json={"url": url})

    def test_address_a_phone_cannot_use_is_refused(self):
        for url in (
            "http://localhost:8099/",
            "http://127.0.0.1:8099/",
            "http://home.example/api/hassio_ingress/key/",
            "http://user:secret@home.example/",
            "http://home.example:port/",
            "ftp://home.example/",
            "http://home.example/" + "a" * 200,
            "",
            None,
        ):
            with self.subTest(url=url):
                self.assertEqual(self.know(url).status_code, 422)
        self.assertEqual(clean_address("https://home.example/eink?a=1#b"), "https://home.example/eink")
        self.assertEqual(screen_link(ADDRESS, "hall"), f"{ADDRESS}?open=screens/hall/choose")

    def test_empty_screen_shows_a_code_until_it_has_content(self):
        preview = f"/api/devices/{self.id}/preview"
        self.assertEqual(self.client.get(preview).status_code, 404)
        self.assertIsNone(self.screen()["start_image"])
        self.assertEqual(self.know().status_code, 200)
        self.assertEqual(self.client.get("/api/info").json()["app_address"], ADDRESS)
        version = self.screen()["start_image"]
        self.assertTrue(version)
        code = self.client.get(preview).content
        self.assertEqual(len(self.client.get(f"/api/devices/{self.id}/frame").content), 400 * 300 // 4)
        self.know("http://other.example/")
        self.assertNotEqual(self.screen()["start_image"], version)

        item = self.client.post(
            "/api/designs/template", data={"name": "Note", "template_id": "text", "values": "{}"}
        ).json()
        self.client.post(f"/api/devices/{self.id}/show", json={"item_id": item["id"]})
        self.assertIsNone(self.screen()["start_image"])
        self.assertNotEqual(self.client.get(preview).content, code)

    def test_code_follows_the_panel_and_its_shape(self):
        self.know()
        for panel, orientation, size in (
            ("picpak_42", "portrait", (300, 400)),
            ("spectra6_133", "landscape", (1600, 1200)),
            ("spectra6_133", "portrait", (1200, 1600)),
        ):
            with self.subTest(panel=panel, orientation=orientation):
                added = self.client.post(
                    "/api/devices", json={"name": "Hall", "panel": panel, "orientation": orientation}
                ).json()
                picture = self.client.get(f"/api/devices/{added['id']}/preview").content
                self.assertEqual(Image.open(io.BytesIO(picture)).size, size)

    def test_linked_frame_gets_the_code(self):
        update_device(self.settings, self.id, {"ble_address": "AA:BB"})
        send = AsyncMock(return_value={"service_response": {}})
        with patch("eink_studio.ha_client._ha_api_post", send):
            self.assertEqual(self.client.post(f"/api/devices/{self.id}/send-frame").status_code, 409)
            send.assert_not_awaited()
            self.know()
            self.client.post(f"/api/devices/{self.id}/send-frame")
        self.assertTrue(send.await_args.args[2]["frame"])

    def test_screen_on_its_way_out_stays_blank(self):
        self.know()
        update_device(self.settings, self.id, {"removing": True})
        self.assertEqual(self.client.get(f"/api/devices/{self.id}/preview").status_code, 404)


if __name__ == "__main__":
    unittest.main()
