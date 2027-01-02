"""PicPaks on Wi-Fi: pairing, fetching images and reporting, against a frame that follows the firmware's rules."""

import io
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio import frame_gate, frame_updates, wifi_frames  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.devices import update_device  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.render import unpack, upside_down  # noqa: E402
from eink_studio.render.updating import with_updating_label  # noqa: E402

MAC = "02:00:00:00:33:9E"


class Door(TestClient):
    """The frame port as frames find it: only what the gate lets through gets to the app, and back."""

    def send(self, request, **kwargs):
        path, _, query = request.url.raw_path.decode().partition("?")
        headers = {name: request.headers[name] for name in frame_gate.HEADERS if name in request.headers}
        if len(request.read()) > frame_gate.MAX_BODY:
            return httpx.Response(413, request=request)
        try:
            frame_gate.check(request.method, path, query, headers, request.content)
        except frame_gate.Refused as refused:
            return httpx.Response(refused.args[0], request=request)
        reply = super().send(request, **kwargs)
        for name in set(reply.headers) - {*frame_gate.SENT_BACK, "content-length"}:
            del reply.headers[name]
        return reply


class Frame:
    """Behaves like the PicPak firmware 0.9.17 by varanu5 in Local REST mode."""

    def __init__(self, http, mac=MAC):
        self.http, self.mac = http, mac
        self.id, self.token, self.etag = "picpak-00339e", "", ""
        self.panel, self.paints, self.press, self.events, self.sleep = None, 0, None, 0, None
        self.knock, self.more, self.answer = None, {}, {}  # (ms ago, mg); what newer firmware reports too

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
        return {"Authorization": "Bearer " + self.token}

    def wake(self, lost_answer=False):
        """One wake-up: pair if needed, fetch, paint, report. Returns the status of the fetch."""
        if not self.token and not self.pair():
            return "waiting"
        headers, query = self.auth(), {}
        if self.press:
            query = {"button": self.press[0], "button_event_id": self.press[1]}
        elif self.knock:
            query = {"knock_ms": self.knock[0], "knock_mg": self.knock[1]}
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
            **self.more,
        }
        if self.press and lost_answer:
            body |= {"button": self.press[0], "button_event_id": self.press[1]}
        if self.knock and lost_answer:
            body |= {"knock_ms": self.knock[0] + 300, "knock_mg": self.knock[1]}
        self.press = self.knock = None
        status = self.http.post(f"/api/v1/device/{self.id}/status", json=body, headers=self.auth())
        assert status.status_code == 200, status.text
        self.answer = status.json()
        self.sleep = self.answer["next_poll_s"]
        return reply.status_code


class Paired:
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
        self.lan = Door(app.state.frame_app)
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


class WifiFrameTests(Paired, unittest.TestCase):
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
        self.assertEqual(shown["firmware"], {"mode": "wifi", "version": "0.9.17"})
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

    def test_a_double_press_does_its_own_action(self):
        device = self.add()
        self.frame.wake()
        settings = self.device(device)["settings"]
        settings["button"]["double"] = {"action": "show_item", "item_id": self.item("black")}
        self.client.put(f"/api/devices/{device}/settings", json=settings)
        self.frame.tap("double")
        self.assertEqual(self.frame.wake(), 200)
        self.assertEqual(self.frame.panel, bytes(30000))
        self.assertEqual(self.device(device)["last_press"]["press"], "double")

    def test_a_frame_hears_whether_to_wait_for_a_second_press(self):
        device = self.add()
        self.frame.wake()
        self.assertFalse(self.device(device)["double_press"])  # firmware before 0.1.7 does not say it can
        path = f"/api/v1/device/{self.frame.id}/status"
        for action, waits in (("show_status", True), ("none", False)):
            settings = self.device(device)["settings"]
            settings["button"]["double"] = {"action": action}
            self.client.put(f"/api/devices/{device}/settings", json=settings)
            answer = self.frame.http.post(path, json={"double_press": True}, headers=self.frame.auth())
            self.assertIs(answer.json()["config"]["double_press"], waits)
        self.assertTrue(self.device(device)["double_press"])

    def test_battery_readings_are_kept(self):
        device = self.add()
        self.frame.wake()
        path, url = f"/api/v1/device/{self.frame.id}/status", f"/api/devices/{device}/battery"
        before = len(self.client.get(url).json())
        for body in (
            {
                "battery_pct": 61,
                "battery_mv": 3880,
                "usb_host": True,
                "moves": 2,
                "pins": [12, 0, 3300, 3],
                "charging": True,
            },
            {"battery_pct": 60},  # firmware before 0.1.9
            {"battery_mv": 3880},  # not without a percentage
            {"battery_pct": 59, "battery_mv": "3880", "usb_host": 1, "moves": -1, "pins": [12, "0", 1, 3]},
        ):
            self.assertEqual(
                self.frame.http.post(path, json=body, headers=self.frame.auth()).status_code, 200
            )
            if body.get("usb_host") is True:
                self.assertEqual(
                    (self.device(device)["battery_mv"], self.device(device)["usb_host"]), (3880, True)
                )
                self.assertIs(self.device(device)["charging"], True)
        self.assertEqual((self.device(device)["battery_mv"], self.device(device)["usb_host"]), (None, False))
        self.assertIsNone(self.device(device)["charging"])  # firmware that does not tell
        kept = self.client.get(url).json()[before:]
        self.assertEqual(
            [(r["percent"], r["mv"], r["usb"], r["moves"], r["pins"]) for r in kept],
            [
                (61, 3880, True, 2, [12, 0, 3300, 3]),
                (60, None, False, None, None),
                (59, None, False, None, None),
            ],
        )
        self.assertEqual(self.client.get("/api/devices/nothing/battery").status_code, 404)
        with patch("eink_studio.battery_log.MAX_READINGS", 2):
            self.frame.http.post(path, json={"battery_pct": 58}, headers=self.frame.auth())
        self.assertEqual([r["percent"] for r in self.client.get(url).json()], [59, 58])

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


class UpdateTests(Paired, unittest.TestCase):
    """New firmware over Wi-Fi. The frame's own checks are in firmware/picpak/tests/check_host.py."""

    def setUp(self):
        super().setUp()
        self.id = self.add()
        self.image = bytes(range(256)) * 250  # two whole parts and a bit
        firmware = {
            "app": self.image,
            "update": {"version": "0.1.14", "size": len(self.image), "sha256": "ab", "signature": "cd"},
        }
        patcher = patch("eink_studio.main.Updates", lambda: frame_updates.Updates(lambda: firmware))
        with patcher:
            app = create_app(self.settings)
        self.client, self.lan = TestClient(app), Door(app.state.frame_app)
        self.frame.pair()  # it was added, so now it gets its key
        self.report()

    def report(self, version="0.1.13", battery=80, **extra):
        body = {"battery_pct": battery, "rssi": -50, "fw_version": version, **extra}
        path = f"/api/v1/device/{self.frame.id}/status"
        reply = self.lan.post(path, json=body, headers=self.frame.auth())
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertLess(len(reply.content), 1024)
        return reply.json().get("update")

    def part(self, number, **headers):
        path = f"/api/v1/device/{self.frame.id}/firmware"
        return self.lan.get(path, params={"part": number}, headers=headers or self.frame.auth())

    def ask(self):
        return self.client.post(f"/api/devices/{self.id}/firmware-update").status_code

    def update(self):
        return self.device(self.id)["update"]

    def test_only_when_asked_and_in_parts(self):
        self.assertIsNone(self.report())
        self.assertEqual(self.update()["state"], None)
        self.assertEqual(self.part(0).status_code, 404)
        self.assertEqual(self.ask(), 200)
        self.assertEqual(self.report()["version"], "0.1.14")
        self.assertEqual(self.part(0, Authorization="Bearer nope").status_code, 401)
        parts = [self.part(n) for n in range(3)]
        self.assertEqual(self.update()["state"], "installing")
        self.assertEqual(b"".join(p.content for p in parts), self.image)
        for wrong in (3, -1, "x", "", "99999"):
            self.assertEqual(self.part(wrong).status_code, 404, wrong)
        self.assertEqual(self.part("²").status_code, 400)  # the gate already refuses it
        self.assertIsNone(self.report("0.1.14"))
        self.assertIsNone(self.update())
        self.assertEqual(self.part(0).status_code, 404)

    def test_what_went_wrong_is_shown_and_not_tried_forever(self):
        self.ask()
        self.assertIsNone(self.report(update_error="signature"))
        self.assertIn("genuine", self.update()["problem"])
        self.assertIsNone(self.report())
        self.ask()
        self.assertIsNone(self.report(update_error="<b>made up"))
        self.assertIn("could not store", self.update()["problem"])
        self.ask()
        for number in range(3):
            self.part(number)
        self.assertIsNone(self.report())
        self.assertIn("went back", self.update()["problem"])
        self.ask()
        for _ in range(3):
            self.assertTrue(self.report())
            self.part(0)
        self.assertIsNone(self.report())
        self.assertIn("could not fetch", self.update()["problem"])

    def test_it_waits_for_the_battery_and_can_be_cancelled(self):
        self.ask()
        self.assertIsNone(self.report(battery=39))
        self.assertTrue(self.update()["charge_first"])
        self.assertTrue(self.report(battery=40))
        self.assertEqual(self.client.delete(f"/api/devices/{self.id}/firmware-update").status_code, 200)
        self.assertIsNone(self.report())
        self.ask()
        self.part(0)
        self.assertEqual(self.client.delete(f"/api/devices/{self.id}/firmware-update").status_code, 409)

    def test_the_app_knows_when_the_frame_is_busy_with_it(self):
        """From the visit that starts it, which is well before the first part: the frame draws its label first."""
        self.assertIsNone(self.update()["progress"])
        self.ask()
        self.assertIsNone(self.update()["progress"])
        self.report(battery=39)
        self.assertIsNone(self.update()["progress"])
        self.report()
        self.assertEqual((self.update()["state"], self.update()["progress"]), ("waiting", 0))
        seen = []
        for number in range(3):
            self.part(number)
            seen.append(self.update()["progress"])
        self.assertEqual(seen, [0, 33, 100])
        self.report("0.1.14")
        self.assertIsNone(self.update())

    def test_a_frame_that_went_quiet_is_not_busy(self):
        clock = [1000.0]
        with patch("eink_studio.frame_updates.time.monotonic", lambda: clock[0]):
            self.ask()
            self.report()
            clock[0] += frame_updates.QUIET + 1
            self.assertEqual((self.update()["state"], self.update()["progress"]), ("waiting", None))
            self.report()
            self.part(0)
            self.part(1)
            self.assertEqual(self.update()["progress"], 33)
            clock[0] += frame_updates.QUIET + 1
            self.assertEqual((self.update()["state"], self.update()["progress"]), ("installing", None))
            self.assertTrue(self.report())  # it goes on at its next visit
            self.assertEqual(self.update()["progress"], 0)
            clock[0] += frame_updates.QUIET + 1
            cancel = f"/api/devices/{self.id}/firmware-update"
            self.assertEqual(self.client.delete(cancel).status_code, 200)
            self.ask()
            self.assertIsNone(self.update()["progress"])  # nothing is left of the one before

    def test_asking_again_starts_from_nothing(self):
        self.ask()
        self.report()
        self.client.delete(f"/api/devices/{self.id}/firmware-update")
        self.assertIsNone(self.update()["progress"])
        self.ask()
        self.assertIsNone(self.update()["progress"])

    def test_all_frames_at_once(self):
        """Only frames that can start now are asked; the simulators, a low battery and a failure are left alone."""
        everyone = lambda: self.client.post("/api/firmware-updates").json()["asked"]  # noqa: E731
        self.report(battery=39)
        self.assertEqual(everyone(), [])
        self.report()
        self.assertEqual(everyone(), [self.id])
        self.assertEqual(self.update()["state"], "waiting")
        self.assertEqual(everyone(), [])  # asked already
        self.assertEqual(self.report()["version"], "0.1.14")
        self.report(update_error="signature")
        self.assertEqual(everyone(), [])
        self.assertEqual(self.update()["state"], "failed")
        self.report("0.1.12")
        self.assertEqual(everyone(), [])

    def look(self):
        """The image a visit fetches, as colour codes of the panel, upright."""
        reply = self.lan.get(f"/api/v1/device/{self.frame.id}/frame", headers=self.frame.auth())
        frame = self.lan.get(urlsplit(reply.json()["url"]).path).content
        return Image.frombytes("L", (400, 300), bytes(unpack(frame)))

    def next_visit(self, **extra):
        body = {"battery_pct": 80, "rssi": -50, "fw_version": "0.1.13", **extra}
        path = f"/api/v1/device/{self.frame.id}/status"
        return self.lan.post(path, json=body, headers=self.frame.auth()).json()["next_poll_s"]

    def test_a_small_label_while_it_updates(self):
        self.show(self.id, self.item("red"))
        plain = self.look()
        self.assertEqual(plain.getextrema(), (3, 3))
        self.ask()
        left, top, right, bottom = ImageChops.difference(plain, self.look()).getbbox()
        self.assertTrue(
            left > 250 and top > 250 and right <= 400 and bottom <= 300, (left, top, right, bottom)
        )
        self.assertGreater(self.next_visit(), 60)
        for number in range(3):
            self.part(number)
        self.assertEqual(self.look(), plain)  # the first visit of the new version
        self.report("0.1.14")
        self.assertEqual(self.look(), plain)

    def test_the_label_leaves_when_the_update_stops(self):
        self.show(self.id, self.item("red"))
        plain = self.look()
        for stopped in ({"update_error": "signature"}, {"battery_pct": 39}):
            self.ask()
            self.assertNotEqual(self.look(), plain)
            self.assertEqual(self.next_visit(**stopped), 60)
            self.assertEqual(self.look(), plain)
            self.assertGreater(self.next_visit(**stopped), 60)
        self.next_visit()
        self.assertNotEqual(self.look(), plain)
        self.client.delete(f"/api/devices/{self.id}/firmware-update")
        self.assertEqual(self.look(), plain)

    def test_the_label_is_upright_however_the_frame_hangs(self):
        white = bytes([0x55]) * 30000
        usual = Image.frombytes("L", (400, 300), bytes(unpack(with_updating_label(white))))
        tall = Image.frombytes("L", (400, 300), bytes(unpack(with_updating_label(white, True))))
        label = usual.crop((250, 250, 400, 300))
        self.assertEqual(tall.rotate(-90, expand=True).crop((150, 350, 300, 400)), label)
        self.assertEqual(set(label.tobytes()), {0, 1})

    def test_versions_that_cannot_update_themselves(self):
        self.report("0.1.12")
        self.assertEqual(self.update()["how"], "again")
        self.assertEqual(self.ask(), 409)
        for version in ("0.1.14", "0.2.0", "0.9.17", "odd"):
            self.report(version)
            self.assertIsNone(self.update(), version)
            self.assertEqual(self.ask(), 409)


if __name__ == "__main__":
    unittest.main()
