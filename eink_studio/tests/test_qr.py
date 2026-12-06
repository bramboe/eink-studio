"""The QR code on Add content: only web addresses, as a standalone SVG an <img> can show."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402


class QrTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(settings))

    def tearDown(self):
        self.tempdir.cleanup()

    def test_web_address_becomes_an_svg(self):
        r = self.client.get("/api/qr", params={"text": "http://192.168.1.10:8099/"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "image/svg+xml")
        self.assertIn('xmlns="http://www.w3.org/2000/svg"', r.text)
        self.assertIn("viewBox", r.text)

    def test_other_text_is_refused(self):
        self.assertEqual(self.client.get("/api/qr", params={"text": "javascript:alert(1)"}).status_code, 422)
        self.assertEqual(
            self.client.get("/api/qr", params={"text": "https://x/" + "a" * 400}).status_code, 422
        )


if __name__ == "__main__":
    unittest.main()
