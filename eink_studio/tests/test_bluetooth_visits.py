"""Check-ins over Bluetooth: a frame, the integration that carries the packets, and the app that opens them.

The frame here is a stand-in. firmware/picpak/tests/check_host.py runs the app against the frame's own C code.
"""

import asyncio
import base64
import hashlib
import importlib
import io
import json
import logging
import secrets
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from cryptography.exceptions import InvalidTag
from PIL import Image, ImageChops

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).resolve().parent)]
from eink_studio import wifi_frames  # noqa: E402
from eink_studio.bluetooth_visits import HELLO, keys_for  # noqa: E402
from eink_studio.devices import update_device  # noqa: E402
from eink_studio.render.frame_screens import own_screen  # noqa: E402
from test_on_panel import seen_from_the_front  # noqa: E402
from test_wifi_frames import MAC, Frame, Paired  # noqa: E402

INTEGRATION = (
    Path(__file__).resolve().parents[1] / "app/eink_studio/integration/custom_components/eink_studio"
)
RED, BLACK = bytes([0xFF]) * 30000, bytes(30000)


class BleakError(Exception):
    pass


class HomeAssistantError(Exception):
    pass


def load():
    names = ["bleak", "homeassistant", "homeassistant.components", "homeassistant.components.bluetooth"]
    names += ["homeassistant.core", "homeassistant.exceptions"]
    fakes = {name: types.ModuleType(name) for name in names}
    fakes["bleak"].BleakError, fakes["bleak"].BleakClient = BleakError, None
    fakes["homeassistant.components"].bluetooth = fakes["homeassistant.components.bluetooth"]
    fakes["homeassistant.core"].callback = lambda function: function
    fakes["homeassistant.exceptions"].HomeAssistantError = HomeAssistantError
    package = types.ModuleType("visits_under_test")
    package.__path__ = [str(INTEGRATION)]
    with patch.dict(sys.modules, {**fakes, "visits_under_test": package}):
        return importlib.import_module("visits_under_test.bluetooth_visits")


carrier = load()


class BluetoothFrame:
    """A frame that is awake, behind the interface of a Bluetooth client."""

    mtu_size = 247

    def __init__(self, token, mac=MAC):
        self.secret = hashlib.sha256(token.encode()).digest()
        self.mac = bytes.fromhex(mac.replace(":", ""))
        self.report = {"fw_version": "0.1.6", "battery_pct": 61}
        self.panel = self.answer = self.keys = None
        self.connections = self.writes = self.lose_after = self.cleared = 0
        self.stale = False
        self.services = self

    def __call__(self, device, timeout=None):
        return self

    async def __aenter__(self):
        self.connections += 1
        self.nonce, self.keys, self.got = secrets.token_bytes(16), None, b""
        self.out = HELLO + self.mac + self.nonce
        return self

    async def __aexit__(self, *_):
        pass

    def get_characteristic(self, uuid):
        return None if self.stale else uuid

    async def clear_cache(self):
        self.stale, self.cleared = False, self.cleared + 1

    async def read_gatt_char(self, uuid):
        assert uuid == carrier.p.VISIT_OUT
        return bytearray(self.out)

    async def write_gatt_char(self, uuid, data, response):
        assert uuid == carrier.p.VISIT_IN and response and len(data) <= self.mtu_size - 3
        self.writes += 1
        if self.lose_after and self.writes >= self.lose_after:
            self.lose_after = 0
            raise BleakError
        if self.keys is None:
            assert len(data) == 16
            self.keys = keys_for(self.secret, self.mac, self.nonce, bytes(data))
            self.out = self.keys[0].encrypt(bytes(12), json.dumps(self.report).encode(), None)
            assert len(self.out) <= 480
            return
        self.got += data
        if len(self.got) - 4 == int.from_bytes(self.got[:4], "big"):
            try:
                plain = self.keys[1].decrypt(bytes(12), self.got[4:], None)
            except InvalidTag:
                self.out = b"\0"
                return
            size = int.from_bytes(plain[:2], "big")
            self.answer, image = json.loads(plain[2 : 2 + size]), plain[2 + size :]
            if image:
                assert len(image) == 30000
                self.panel, self.report["etag"] = image, self.answer["etag"]
            self.out = b"\x01"


class VisitTests(Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.device_id = self.add()
        self.show(self.device_id, self.item("red"))
        self.frame.wake()  # the first visit is always over Wi-Fi: that is where the key comes from
        self.radio = BluetoothFrame(self.frame.token)
        self.sent = []

    async def async_bluetooth_visit(self, packet):
        self.sent.append(packet)
        reply = self.client.post("/api/bluetooth-visits", json=packet)
        if reply.status_code != 200:
            raise HomeAssistantError(reply.text)
        return reply.json()

    def wake(self, radio=None, rssi=-71):
        info = SimpleNamespace(address=MAC, device=object(), rssi=rssi)
        with (
            patch.object(carrier, "BleakClient", radio or self.radio),
            patch.object(carrier.asyncio, "sleep", AsyncMock()),
        ):
            return asyncio.run(carrier.visit(self, info))

    def screen(self):
        return self.device(self.device_id)

    def test_a_whole_visit(self):
        self.assertTrue(self.wake())
        self.assertEqual(self.radio.panel, RED)
        seen = self.screen()
        self.assertEqual((seen["battery_percent"], seen["rssi"], seen["last_link"]), (61, -71, "bluetooth"))
        self.assertEqual(seen["firmware"], {"mode": "wifi", "version": "0.1.6"})
        self.assertFalse(seen["waiting_for_checkin"])
        self.assertTrue(seen["available"])
        self.assertEqual(self.radio.answer["next_poll_s"], seen["expected_checkin_seconds"])
        self.assertEqual(self.radio.answer["config"]["connection"], "ble_wifi")
        carried = json.dumps(self.sent)
        self.assertNotIn(self.frame.token, carried)
        self.assertNotIn(base64.b64encode(b'"battery_pct"').decode()[2:-4], carried)

    def test_nothing_new_sends_no_image(self):
        self.wake()
        writes, self.radio.panel = self.radio.writes, None
        self.assertTrue(self.wake())
        self.assertIsNone(self.radio.panel)
        self.assertLess(self.radio.writes - writes, 6)
        self.assertNotIn("etag", self.radio.answer)

    def test_wifi_and_bluetooth_agree_on_what_is_shown(self):
        self.radio.report["etag"] = self.frame.etag
        self.wake()
        self.assertIsNone(self.radio.panel)
        self.assertEqual(self.frame.wake(), 304)
        self.assertEqual(self.screen()["last_link"], "wifi")

    def test_an_image_only_counts_once_the_frame_has_it(self):
        self.show(self.device_id, self.item("black"))
        real = carrier._pass_on

        async def tampered(api, packet):
            answer = await real(api, packet)
            if "report" in packet:
                answer["data"] = answer["data"][:-1] + bytes([answer["data"][-1] ^ 1])
            return answer

        with patch.object(carrier, "_pass_on", tampered), self.assertLogs(carrier._LOGGER, "WARNING"):
            self.assertFalse(self.wake())
        self.assertIsNone(self.radio.panel)
        self.assertTrue(self.screen()["waiting_for_checkin"])
        self.assertTrue(self.wake())
        self.assertEqual(self.radio.panel, BLACK)
        self.assertFalse(self.screen()["waiting_for_checkin"])

    def test_who_has_no_key_gets_nothing(self):
        for radio in (BluetoothFrame("guess"), BluetoothFrame(self.frame.token, "02:00:00:00:00:01")):
            with self.subTest(mac=radio.mac), self.assertLogs(carrier._LOGGER, "WARNING"):
                before = self.screen()["last_seen"]
                self.assertFalse(self.wake(radio))
                self.assertIsNone(radio.answer)
                self.assertEqual(self.screen()["last_seen"], before)

    def test_old_packets_are_worthless(self):
        self.wake()
        hello, report, done = self.sent
        for packet in (report, done, {"visit": "guess", "done": True}, {"visit": None, "report": "AAAA"}):
            self.assertIn("refused", self.client.post("/api/bluetooth-visits", json=packet).json())
        again = self.client.post("/api/bluetooth-visits", json=hello).json()
        replayed = {**report, "visit": again["visit"]}
        self.assertIn("refused", self.client.post("/api/bluetooth-visits", json=replayed).json())
        fresh = self.client.post("/api/bluetooth-visits", json=hello).json()
        early = {"visit": fresh["visit"], "done": True}
        self.assertIn("refused", self.client.post("/api/bluetooth-visits", json=early).json())

    def test_nonsense(self):
        post = self.client.post
        for hello in (b"", b"EB\x01short", b"XX\x01" + bytes(22), HELLO + bytes(23)):
            packet = {"hello": base64.b64encode(hello).decode()}
            self.assertIn("refused", post("/api/bluetooth-visits", json=packet).json())
        self.assertEqual(post("/api/bluetooth-visits", json={"hello": "%"}).status_code, 422)
        self.assertEqual(post("/api/bluetooth-visits", json={"hello": 5}).status_code, 422)
        self.assertEqual(self.lan.post("/api/bluetooth-visits", json={}).status_code, 404)

    def test_a_press_counts_once_over_both(self):
        settings = self.screen()["settings"]
        settings["button"]["single"] = {"action": "show_item", "item_id": self.item("black")}
        self.client.put(f"/api/devices/{self.device_id}/settings", json=settings)
        self.radio.report |= {"button": "right", "button_event_id": 77}
        self.radio.lose_after = 5
        self.assertTrue(self.wake())
        self.assertEqual((self.radio.connections, self.radio.panel), (2, BLACK))
        entries = self.client.get(f"/api/devices/{self.device_id}/activity").json()
        self.assertEqual(sum(e["kind"] == "press" for e in entries), 1)

    def test_a_knock_over_bluetooth_meets_one_over_wifi(self):
        other = Frame(self.lan, "02:00:00:00:44:AF")
        other.wake()
        body = {"kind": "wifi", "discovery_token": "wifi:" + other.mac, "name": "Hall"}
        hall = self.client.post("/api/devices", json=body).json()["id"]
        start = self.client.post("/api/groups/pairing", json={"after": None}).json()["number"]
        other.knock = (1200, 2000)
        other.wake()
        self.radio.report |= {"knock_ms": 1900, "knock_mg": 1800}
        self.assertTrue(self.wake())
        self.assertIs(self.radio.answer["grouping"], True)
        heard = self.client.post("/api/groups/pairing", json={"after": start}).json()["heard"]
        self.assertEqual(heard[-1], {"kind": "tap", "device_ids": [hall, self.device_id]})

    def test_remembered_services_are_read_again(self):
        self.radio.stale = True
        self.assertTrue(self.wake())
        self.assertEqual((self.radio.cleared, self.radio.connections), (1, 2))

    def test_it_gives_up_quietly(self):
        with patch.object(BluetoothFrame, "__aenter__", AsyncMock(side_effect=BleakError)):
            self.assertFalse(self.wake())

    def test_the_choice_reaches_the_frame(self):
        settings = {**self.screen()["settings"], "connection": "ble"}
        reply = self.client.put(f"/api/devices/{self.device_id}/settings", json=settings)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.wake()
        self.assertEqual(self.radio.answer["config"]["connection"], "ble")
        status = self.lan.post(
            f"/api/v1/device/{self.frame.id}/status", json={}, headers=self.frame.auth()
        ).json()
        self.assertEqual(status["config"]["connection"], "ble")

    def test_identify_shows_once(self):
        self.wake()
        self.client.post(f"/api/devices/{self.device_id}/identify")
        self.wake()
        self.assertNotEqual(self.radio.panel, RED)
        self.wake()
        self.assertEqual(self.radio.panel, RED)

    def test_removing_waits_for_the_blank_image(self):
        self.wake()
        self.client.delete(f"/api/devices/{self.device_id}?clear=true")
        self.assertTrue(self.wake())
        self.assertEqual(self.radio.panel, bytes([0x55]) * 30000)
        self.assertTrue(self.screen()["removing"])
        self.assertTrue(self.wake())
        self.assertNotIn(self.device_id, [d["id"] for d in self.client.get("/api/devices").json()])
        with self.assertLogs(carrier._LOGGER, "WARNING"):
            self.assertFalse(self.wake())

    def test_an_update_is_offered_and_a_wifi_problem_told(self):
        offer = {"version": "0.9.0", "state": "waiting", "asked_at": "x", "tries": 0}
        update = {"version": "0.9.0", "size": 1, "sha256": "00", "signature": "00"}
        with patch("eink_studio.frame_updates.Updates.offer", return_value=update):
            update_device(self.settings, self.device_id, {"firmware_update": offer})
            self.radio.report["fw_version"] = (
                "0.1.12"  # knows only the old signing key, so it would refuse this
            )
            self.wake()
            self.assertNotIn("update", self.radio.answer)
            self.assertEqual(self.screen()["update"]["how"], "again")
            self.assertIsNone(self.screen()["update"]["state"])  # nothing keeps waiting for it
            update_device(self.settings, self.device_id, {"firmware_update": offer})
            self.radio.report["fw_version"] = "0.1.13"
            self.wake()
            self.assertEqual(self.radio.answer["update"], update)
            self.radio.report["update_error"] = "wifi"
            self.wake()
            self.assertNotIn("update", self.radio.answer)
            self.assertIn("only goes over Wi-Fi", self.screen()["update"]["problem"])

    def test_the_frame_tells_what_is_on_its_panel(self):
        def told():
            there = self.screen()["on_panel"]
            return there["screen"], there["confirmed"]

        def picture():
            reply = self.client.get(f"/api/devices/{self.device_id}/panel-image")
            return Image.open(io.BytesIO(reply.content)).convert("RGB")

        self.wake()
        self.assertEqual(told(), (None, False))
        self.wake()
        self.assertEqual(told(), (None, True))
        self.assertIsNone(ImageChops.difference(picture(), seen_from_the_front(self.radio.panel)).getbbox())
        self.radio.report = {
            "fw_version": "0.1.13",
            "battery_pct": 61,
            "screen": "charged",
            "value": "1 h 5 min",
            "stays": True,
        }
        self.wake()
        self.assertEqual(told(), ("charged", True))
        wanted = own_screen("charged", "PicPak 33:9E", "1 h 5 min", "0.1.13").preview_image()
        self.assertIsNone(ImageChops.difference(picture(), wanted).getbbox())

    def test_the_longest_report_fits(self):
        report = {
            "battery_pct": 100,
            "charging": False,
            "battery_mv": 4180,
            "usb_host": False,
            "moves": 999,
            "pins": [3300, 1, 3300, 1],
            "screen": "charging",
            "value": "9999 h 59 min",
            "stays": True,
            "fw_version": "0.1.13",
            "bluetooth": True,
            "double_press": True,
            "update_error": "signature",
            "button": "refresh",
            "button_event_id": 2**32 - 1,
        }
        self.assertLessEqual(len(json.dumps(report, separators=(",", ":"))), 460)  # BLE_REPORT_MAX
        # A knock takes the place of a press, and its two fields at most the room in knock.h.
        knock = json.dumps({"knock_ms": 599_999, "knock_mg": 16_000}, separators=(",", ":"))
        self.assertLessEqual(len(knock) - 1, 40)  # KNOCK_TEXT
        del report["button"], report["button_event_id"]
        self.assertLessEqual(len(json.dumps(report, separators=(",", ":"))) + 40, 460)

    def test_a_new_key_for_the_frame_ends_the_old_one(self):
        wifi_frames.allow_again(self.settings, self.device_id)
        self.frame.pair()
        with self.assertLogs(carrier._LOGGER, "WARNING"):
            self.assertFalse(self.wake())
        self.assertTrue(self.wake(BluetoothFrame(self.frame.token)))


class ListenTests(unittest.TestCase):
    def test_only_our_frames_and_one_visit_at_a_time(self):
        tasks, asked = [], {}

        def register(hass, heard, matcher, mode):
            asked.update(heard=heard, matcher=matcher)
            return "stop"

        bluetooth = SimpleNamespace(
            async_register_callback=register,
            async_ble_device_from_address=lambda *a, **k: None,
            BluetoothScanningMode=SimpleNamespace(PASSIVE="passive"),
        )
        entry = SimpleNamespace(async_create_background_task=lambda hass, job, name: tasks.append(job))
        devices = {"a": {"wifi": {"mac": MAC}}, "b": {}, "c": {"wifi": None}}
        coordinator = SimpleNamespace(data=devices, api=None, async_request_refresh=AsyncMock())
        with (
            patch.object(carrier, "bluetooth", bluetooth),
            patch.object(carrier, "visit", AsyncMock(return_value=True)),
        ):
            self.assertEqual(carrier.listen_for_frames(None, entry, coordinator), "stop")
            self.assertEqual(asked["matcher"], {"service_uuid": carrier.p.VISIT_SERVICE, "connectable": True})
            for address in ("02:00:00:00:00:01", MAC.lower(), MAC):
                asked["heard"](SimpleNamespace(address=address), None)
            self.assertEqual(len(tasks), 1)
            asyncio.run(tasks.pop())
            coordinator.async_request_refresh.assert_awaited_once()
            asked["heard"](SimpleNamespace(address=MAC), None)
            self.assertEqual(len(tasks), 1)
            tasks.pop().close()

    def test_a_frame_that_checks_in_is_not_a_new_frame(self):
        self.assertIsNone(carrier.p.device_kind(None, [carrier.p.VISIT_SERVICE], {0xFFFF: b"1234"}))


if __name__ == "__main__":
    logging.disable(logging.NOTSET)
    unittest.main()
