"""PicPaks on Wi-Fi: pairing, fetching images and reporting, against a frame that follows the firmware's rules."""

import io
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio import wifi_frames  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.devices import update_device  # noqa: E402
from eink_studio.frame_server import upside_down  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

MAC = "02:00:00:00:33:9E"


class Frame:
    """Behaves like varanu5/picpak-tesserae-client 0.9.17 in Local REST mode."""

    def __init__(self, http, mac=MAC):
        self.http, self.mac = http, mac
        self.id, self.token, self.etag = "picpak-00339e", "", ""
        self.panel, self.paints, self.press, self.events, self.sleep = None, 0, None, 0, None

    def tap(self, button):
        self.events += 1
        self.press = (button, self.events)

    def pair(self):
        reply = self.http.post(
            "/api/v1/device/discover",
            json={
                "device_id": self.id,
                "mac": self.mac,
                "kind": "picpak_client",
                "panel_w": 400,
                "panel_h": 300,
                "fw_version": "0.9.17",
            },
        )
        assert reply.status_code == 200, reply.text
        body = reply.json()
        if not body["registered"]:
            self.sleep = body["retry_after_s"]
            return False
        assert len(body["device_token"]) < 80 and len(body["device_id"]) < 64
        self.id, self.token = body["device_id"], body["device_token"]
        return True

    def auth(self):
        return {"Authorization": "Bearer " + self.token, "X-Tesserae-Token": self.token}

    def wake(self, lost_answer=False):
        """One wake-up: pair if needed, fetch, paint, report. Returns the status of the fetch."""
        if not self.token and not self.pair():
            return "waiting"
        headers, query = self.auth(), {}
        if self.press:
            query = {"button": self.press[0], "button_event_id": self.press[1]}
        if self.etag and query.get("button") != "refresh":
            headers["If-None-Match"] = self.etag
        reply = self.http.get(f"/api/v1/device/{self.id}/frame", params=query, headers=headers)
        if reply.status_code in (401, 403):
            self.token = self.etag = ""
            return reply.status_code
        if reply.status_code == 200:
            etag = reply.headers["ETag"]
            assert len(etag) < 80
            address = urlsplit(reply.json()["url"])
            image = self.http.get(
                address.path, follow_redirects=False
            )  # without the key, as the firmware does
            assert image.status_code == 200 and len(image.content) == 30000
            self.panel, self.etag, self.paints = image.content, etag, self.paints + 1
        body = {
            "battery_mv": 3900,
            "battery_pct": 61,
            "rssi": -58,
            "fw_version": "0.9.17",
            "wake_reason": "timer",
        }
        if self.press and lost_answer:
            body |= {"button": self.press[0], "button_event_id": self.press[1]}
        self.press = None
        status = self.http.post(f"/api/v1/device/{self.id}/status", json=body, headers=self.auth())
        assert status.status_code == 200, status.text
        self.sleep = status.json()["next_poll_s"]
        return reply.status_code


class WifiFrameTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(
            data_dir=Path(folder.name),
            log_level="info",
            install_integration=False,
            ha_config_dir=None,
            supervisor_token=None,
        )
        app = create_app(self.settings)
        self.client = TestClient(app)
        self.lan = TestClient(app.state.frame_app)
        self.frame = Frame(self.lan)

    def add(self, **extra):
        self.frame.wake()
        reply = self.client.post(
            "/api/devices", json={"kind": "wifi", "discovery_token": "wifi:" + MAC, "name": "Wall", **extra}
        )
        self.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()["id"]

    def item(self, colour):
        picture = io.BytesIO()
        Image.new("RGB", (400, 300), colour).save(picture, "PNG")
        reply = self.client.post(
            "/api/designs",
            data={"name": colour},
            files={"file": ("a.png", picture.getvalue(), "image/png")},
        )
        self.assertLess(reply.status_code, 300, reply.text)
        return reply.json()["id"]

    def show(self, device, item):
        reply = self.client.post(
            "/api/devices/assign",
            json={"device_ids": [device], "assignment": {"type": "item", "item_id": item}},
        )
        self.assertLess(reply.status_code, 300, reply.text)

    def device(self, device_id):
        return next(d for d in self.client.get("/api/devices").json() if d["id"] == device_id)

    def test_a_frame_gets_nothing_until_it_is_added(self):
        self.assertEqual(self.frame.wake(), "waiting")
        self.assertEqual(self.frame.sleep, 60)
        rows = self.client.get("/api/devices/discovered").json()
        self.assertEqual([(r["address"], r["already_added"]) for r in rows], [("wifi:" + MAC, False)])
        self.assertEqual(self.lan.get("/api/v1/device/picpak-00339e/frame").status_code, 401)

    def test_it_connects_fetches_and_only_repaints_when_something_changed(self):
        device = self.add()
        self.show(device, self.item("red"))
        self.assertTrue(self.device(device)["waiting_for_checkin"])
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual(self.frame.panel, bytes([0xFF]) * 30000)  # red on every pixel
        self.assertEqual(self.frame.wake(), 304)
        shown = self.device(device)
        self.assertFalse(shown["waiting_for_checkin"])
        self.assertEqual((shown["battery_percent"], shown["rssi"]), (61, -58))
        self.assertEqual(shown["firmware"], {"mode": "tesserae", "version": "0.9.17"})
        self.assertIsNotNone(shown["next_checkin"])
        self.assertEqual(self.frame.sleep, shown["expected_checkin_seconds"])
        self.show(device, self.item("black"))
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual((self.frame.panel, self.frame.paints), (bytes(30000), 2))

    def test_the_key_is_kept_as_a_hash_and_handed_out_once(self):
        device = self.add()
        self.frame.wake()
        stored = (self.settings.data_dir / "frame-keys.json").read_text()
        self.assertNotIn(self.frame.token, stored)
        self.assertNotIn(self.frame.token, self.client.get("/api/devices").text)
        stranger = Frame(self.lan)  # says it is this frame, after the real one connected
        self.assertEqual(self.client.get("/api/devices/discovered").json(), [])
        self.assertEqual(stranger.wake(), "waiting")
        self.assertEqual(
            [r["device_id"] for r in self.client.get("/api/devices/discovered").json()], [device]
        )
        self.assertIn(self.frame.wake(), (204, 304, 200))
        self.assertEqual(self.client.post(f"/api/devices/{device}/reconnect").status_code, 200)
        self.assertTrue(stranger.pair())

    def test_image_addresses_do_not_last(self):
        device = self.add()
        self.show(device, self.item("red"))
        self.frame.wake()
        first = self.lan.get(f"/api/v1/device/{self.frame.id}/frame", headers=self.frame.auth()).json()["url"]
        self.lan.get(f"/api/v1/device/{self.frame.id}/frame", headers=self.frame.auth())
        self.assertEqual(self.lan.get(first).status_code, 404)
        self.assertEqual(self.lan.get("/api/v1/image/guess").status_code, 404)

    def test_a_press_counts_once_and_the_new_item_comes_back_at_once(self):
        device = self.add()
        self.frame.wake()
        item = self.item("black")
        settings = self.device(device)["settings"]
        settings["button"]["single"] = {"action": "show_item", "item_id": item}
        self.assertEqual(self.client.put(f"/api/devices/{device}/settings", json=settings).status_code, 200)
        self.frame.tap("right")
        self.assertEqual(self.frame.wake(lost_answer=True), 200)
        self.assertEqual(self.frame.panel, bytes(30000))
        entries = self.client.get(f"/api/devices/{device}/activity").json()
        self.assertEqual(sum(e["kind"] == "press" for e in entries), 1, entries)

    def test_a_press_whose_action_fails_still_brings_the_image(self):
        device = self.add()
        self.show(device, self.item("red"))
        settings = self.device(device)["settings"]
        settings["button"]["single"] = {"action": "next_item"}
        self.client.put(f"/api/devices/{device}/settings", json=settings)
        self.frame.tap("right")
        self.assertEqual(self.frame.wake(), 200)

    def test_removing_with_a_blank_image_waits_for_the_frame(self):
        device = self.add()
        self.show(device, self.item("red"))
        self.frame.wake()
        self.client.delete(f"/api/devices/{device}?clear=true")
        self.assertTrue(self.device(device)["removing"])
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual(self.frame.panel, bytes([0x55]) * 30000)
        self.assertNotIn(device, [d["id"] for d in self.client.get("/api/devices").json()])
        self.assertEqual(self.frame.wake(), 401)
        self.assertEqual(self.frame.wake(), "waiting")

    def test_removing_at_once_takes_the_key_away(self):
        device = self.add()
        self.frame.wake()
        self.client.delete(f"/api/devices/{device}?clear=false")
        self.assertEqual(self.frame.wake(), 401)

    def test_identify_shows_once(self):
        device = self.add()
        self.show(device, self.item("red"))
        self.frame.wake()
        self.assertTrue(self.client.post(f"/api/devices/{device}/identify").json()["queued"])
        self.assertEqual(self.frame.wake(), 200)
        self.assertNotEqual(self.frame.panel, bytes([0xFF]) * 30000)
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual(self.frame.panel, bytes([0xFF]) * 30000)

    def test_the_app_does_not_check_in_for_it(self):
        device = self.add()
        self.frame.wake()
        update_device(self.settings, device, {"next_checkin": "2020-01-01T00:00:00+00:00"})
        before = self.device(device)
        self.assertFalse(before["available"])
        self.assertEqual(self.device(device)["last_seen"], before["last_seen"])
        self.assertEqual(self.client.post(f"/api/devices/{device}/refresh").status_code, 409)
        self.frame.wake()
        self.assertTrue(self.device(device)["available"])

    def test_the_frame_port_offers_nothing_else(self):
        for path in ("/api/devices", "/api/designs", "/api/info", "/docs", "/openapi.json"):
            self.assertEqual(self.lan.get(path).status_code, 404, path)
        self.assertEqual(self.client.get("/api/v1/device/x/frame").status_code, 404)

    def test_bad_requests_are_refused(self):
        post = self.lan.post
        self.assertEqual(post("/api/v1/device/discover", content=b"x" * 5000).status_code, 413)
        self.assertEqual(post("/api/v1/device/discover", content=b"nope").status_code, 400)
        self.assertEqual(
            post("/api/v1/device/discover", json={"mac": "x", "kind": "picpak_client"}).status_code, 422
        )
        self.assertEqual(post("/api/v1/device/register", json={}).status_code, 403)
        body = {"kind": "wifi", "discovery_token": "wifi:" + MAC, "name": "Wall"}
        self.assertEqual(self.client.post("/api/devices", json=body).status_code, 422)
        self.add()
        self.assertEqual(self.client.post("/api/devices", json=body).status_code, 409)

    def test_wifi_frames_stay_visible_when_bluetooth_fails(self):
        self.frame.wake()
        broken = AsyncMock(side_effect=HTTPException(503, "no integration"))
        with (
            patch.object(Settings, "is_ha_app", True),
            patch("eink_studio.routes.devices.ha_client._ha_api_post", broken),
        ):
            self.assertEqual(len(self.client.get("/api/devices/discovered").json()), 1)

    def test_a_crowd_of_unknown_frames_is_limited(self):
        waiting = wifi_frames.Waiting()
        for n in range(100):
            waiting.note(f"02:00:00:00:00:{n:02X}", "picpak-1", "1")
        self.assertEqual(len(waiting.rows()), wifi_frames.MAX_SEEN)

    def test_night_lasts_until_the_morning(self):
        cfg = {"checkin_minutes": 30, "night": {"from": "23:00", "to": "07:00"}}
        wake = wifi_frames.next_wake
        self.assertEqual(wake(cfg, datetime(2026, 1, 1, 12, 0)), 1800)
        self.assertEqual(wake(cfg, datetime(2026, 1, 1, 22, 45)), 8 * 3600 + 900)
        self.assertEqual(wake(cfg, datetime(2026, 1, 2, 1, 0)), 6 * 3600)
        self.assertEqual(wake(cfg, datetime(2026, 1, 2, 6, 45)), 1800)

    def test_upside_down_turns_every_pixel(self):
        self.assertEqual(upside_down(bytes([0b00011011, 0])), bytes([0, 0b11100100]))


if __name__ == "__main__":
    unittest.main()
