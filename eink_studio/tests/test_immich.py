"""Unit tests for secret-safe Immich configuration and response handling."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from eink_studio.immich import ImmichError, load_config, parse_assets, save_config, validate_connection


class ImmichTests(unittest.TestCase):
    def test_connection_url_is_normalized_and_restricted(self):
        self.assertEqual(
            validate_connection("http://immich.local:2283/", "secret"),
            ("http://immich.local:2283", "secret"),
        )
        for url in ("ftp://immich", "http://user:pass@immich", "http://immich?x=1", "http://[bad"):
            with self.subTest(url=url), self.assertRaises(ImmichError):
                validate_connection(url, "secret")

    def test_api_key_is_persisted_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            save_config(root, "http://immich.local:2283", "private-key")
            self.assertEqual(load_config(root), {"url": "http://immich.local:2283", "api_key": "private-key"})
            self.assertEqual((root / "immich.json").stat().st_mode & 0o777, 0o600)

    def test_asset_parser_keeps_only_safe_display_fields(self):
        assets = parse_assets(
            {
                "assets": {
                    "items": [
                        {
                            "id": "abc",
                            "originalFileName": "photo.jpg",
                            "fileCreatedAt": "2026-11-30",
                            "type": "IMAGE",
                            "originalPath": "/private/path",
                        },
                        {"originalFileName": "no-id.jpg"},
                    ]
                }
            }
        )
        self.assertEqual(
            assets, [{"id": "abc", "name": "photo.jpg", "created_at": "2026-11-30", "type": "IMAGE"}]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
