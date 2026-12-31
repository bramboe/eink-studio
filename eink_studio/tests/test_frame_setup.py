"""Putting a frame on Wi-Fi: the encrypted exchange, the view in Home Assistant and the route in the app.

The frame's side here is a small stand-in. firmware/picpak/tests/check_host.py runs the same client against the
C code that the frame itself runs.
"""

import asyncio
import importlib
import json
import logging
import secrets
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).parent)]

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from test_wifi_frames import Door  # noqa: E402

INTEGRATION = (
    Path(__file__).resolve().parents[1] / "app/eink_studio/integration/custom_components/eink_studio"
)
ADDRESS, CODE, PASSWORD = "02:00:00:00:33:9E", "048213", "correct horse"


class BleakError(Exception):
    pass


def load():
    """The integration's modules with just enough of Home Assistant around them."""
    names = ["bleak", "homeassistant", "homeassistant.components"]
    names += ["homeassistant.components." + n for n in ("bluetooth", "http", "network")]
    fakes = {name: types.ModuleType(name) for name in names}
    fakes["bleak"].BleakError, fakes["bleak"].BleakClient = BleakError, None
    fakes["homeassistant.components"].bluetooth = fakes["homeassistant.components.bluetooth"]
    fakes["homeassistant.components.bluetooth"].async_discovered_service_info = None

    class View:
        def json(self, data, status_code=200):
            return status_code, data

    fakes["homeassistant.components.http"].HomeAssistantView = View
    fakes["homeassistant.components.network"].async_get_source_ip = AsyncMock(return_value="192.0.2.5")
    package = types.ModuleType("studio_under_test")
    package.__path__ = [str(INTEGRATION)]
    with patch.dict(sys.modules, {**fakes, "studio_under_test": package}):
        setup = importlib.import_module("studio_under_test.frame_setup")
        return setup, sys.modules["studio_under_test.secure_setup"]


setup, secure = load()


class Frame:
    """A frame that shows CODE, behind the interface of a Bluetooth client."""

    def __init__(self, info=None, timeout=None):
        self.is_connected, self.services = True, self
        self.answers, self.joined, self.wrong = {}, None, 0
        self.step, self.error = "idle", None
        self.salt = b"\x80" + secrets.token_bytes(15)
        x = secure.number(secure.digest(self.salt, secure.digest(secure.USERNAME, b":", CODE.encode())))
        self.verifier = pow(5, x, secure.PRIME)

    async def __aenter__(self):
        self.is_connected = True
        return self

    async def __aexit__(self, *_):
        self.is_connected = False

    def get_characteristic(self, uuid):
        return uuid

    async def write_gatt_char(self, channel, data, response):
        assert response
        self.answers[channel] = self.session(data) if channel == setup.p.SETUP_SESSION else self.app(data)

    async def read_gatt_char(self, channel):
        return bytearray(self.answers[channel])

    def session(self, data):
        payload = secure.unpack(secure.unpack(data)[12])
        kind = payload.get(1, 0)
        fields = secure.unpack(payload[20 + kind])
        if kind == 0:
            if self.wrong >= 5:
                raise BleakError
            self.theirs, secret = fields[2], secrets.randbits(256)
            assert len(self.theirs) == secure.SIZE
            public = (secure.MULTIPLIER * self.verifier + pow(5, secret, secure.PRIME)) % secure.PRIME
            self.ours = secure.short(public)
            u = secure.number(secure.digest(self.theirs, secure.padded(public)))
            shared = pow(
                secure.number(self.theirs) * pow(self.verifier, u, secure.PRIME), secret, secure.PRIME
            )
            self.key = secure.digest(secure.short(shared))
            return secure.message(1, [(2, self.ours), (3, self.salt)])
        name = secure.digest(secure.USERNAME)
        proof = secure.digest(secure.GROUP, name, self.salt, self.theirs, self.ours, self.key)
        if fields[1] != proof:
            self.wrong += 1
            raise BleakError
        self.nonce, self.count = secrets.token_bytes(8), 1
        nonce = self.nonce + self.count.to_bytes(4, "big")
        return secure.message(3, [(2, secure.digest(self.theirs, proof, self.key)), (3, nonce)])

    def app(self, data):
        def nonce():
            self.count += 1
            return self.nonce + (self.count - 1).to_bytes(4, "big")

        cipher = AESGCM(self.key[:32])
        asked = json.loads(cipher.decrypt(nonce(), data, None))
        answer = {"step": self.step, "version": "0.1.0", "battery": 71}
        if asked["op"] == "scan":
            self.step = "scanned"
        elif asked["op"] == "join":
            self.joined, self.step = asked, "failed" if self.error else "done"
        elif self.step == "scanned":
            answer["networks"] = [["Home", -52, 1], ["Café", -80, 0]]
        if self.error and self.step == "failed":
            answer["error"] = self.error
        return cipher.encrypt(nonce(), json.dumps(answer).encode(), None)


class Request(dict):
    def __init__(self, payload, admin=True):
        super().__init__(hass_user=types.SimpleNamespace(is_admin=admin))
        self.payload = payload

    async def json(self):
        return self.payload


class ViewTests(unittest.TestCase):
    def ask(self, frame, admin=True, seen=True, **payload):
        info = types.SimpleNamespace(
            address=ADDRESS,
            name="x",
            service_uuids=[setup.p.SETUP_SERVICE],
            manufacturer_data={},
            device=None,
        )
        request = Request({"address": ADDRESS, "code": CODE, **payload}, admin)
        with (
            patch.object(setup.bluetooth, "async_discovered_service_info", lambda *_, **__: [info] * seen),
            patch.object(setup, "BleakClient", lambda *_, **__: frame),
        ):
            return asyncio.run(setup.FrameSetupView(None).post(request))

    def join(self, frame, **extra):
        return self.ask(frame, ssid="Home", password=PASSWORD, server="http://192.0.2.5:8766", **extra)

    def test_the_code_gives_the_networks_and_our_own_address(self):
        status, answer = self.ask(Frame())
        self.assertEqual(status, 200)
        self.assertEqual([n["ssid"] for n in answer["networks"]], ["Home", "Café"])
        self.assertEqual([n["secure"] for n in answer["networks"]], [True, False])
        self.assertEqual((answer["server"], answer["battery"]), ("http://192.0.2.5:8766", 71))

    def test_it_joins_and_never_logs_the_password(self):
        frame = Frame()
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.debug("start")
            self.assertEqual(self.join(frame), (200, {"connected": True}))
            frame = Frame()
            frame.error = "password"
            self.assertEqual(self.join(frame)[1]["field"], "password")
        self.assertEqual((frame.joined["ssid"], frame.joined["password"]), ("Home", PASSWORD))
        self.assertNotIn(PASSWORD, "\n".join(logs.output))

    def test_joining_waits_while_the_frame_shows_that_the_code_was_right(self):
        frame, tries = Frame(), []
        arrive = frame.__aenter__

        class Away:
            async def __aenter__(self):
                tries.append(1)
                if len(tries) < 3:
                    raise BleakError("not there")
                return await arrive()

            async def __aexit__(self, *_):
                pass

        with patch.object(setup.asyncio, "sleep", AsyncMock()):
            self.assertEqual(self.join(Away()), (200, {"connected": True}))
            self.assertEqual(len(tries), 3)
            tries.clear()
            self.assertIn("Lost contact", self.ask(Away())[1]["error"])  # the code itself is not waited for
            self.assertEqual(len(tries), 1)

    def test_a_wrong_code_says_so_and_five_close_the_frame(self):
        frame = Frame()
        for _ in range(5):
            answer = self.ask(frame, code="111111")[1]
            self.assertEqual(answer, {"error": "That is not the code on the frame.", "field": "code"})
        self.assertIn("new code", self.ask(frame)[1]["error"])

    def test_another_frame_cannot_pretend_to_know_the_code(self):
        frame = Frame()
        honest = frame.session

        def liar(data):
            answer = honest(data)
            if secure.unpack(secure.unpack(answer)[12]).get(1) == 3:
                return secure.message(3, [(2, bytes(64)), (3, bytes(12))])
            return answer

        frame.session = liar
        self.assertIn("error", self.join(frame)[1])
        self.assertIsNone(frame.joined)

    def test_requests_that_are_not_right(self):
        self.assertEqual(self.ask(Frame(), admin=False)[0], 403)
        for bad in ({"code": "12345"}, {"code": "12345६"}, {"ssid": "Home"}, {"ssid": 5}, {"ssid": "x" * 33}):
            self.assertEqual(self.ask(Frame(), **bad)[0], 400, bad)
        self.assertIn("not in reach", self.ask(Frame(), seen=False)[1]["error"])

    def test_the_kind_follows_from_the_service(self):
        self.assertEqual(setup.p.device_kind(None, [setup.p.SETUP_SERVICE.upper()], None), "studio")


class RouteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(
            data_dir=Path(folder.name),
            log_level="info",
            install_integration=False,
            ha_config_dir=None,
            supervisor_token="test",
        )
        app = create_app(self.settings)
        self.client, self.lan = TestClient(app), Door(app.state.frame_app)
        self.sent, self.reply, self.advert = [], {"connected": True}, {}
        patcher = patch("eink_studio.ha_client._ha_api_post", new_callable=AsyncMock)
        patcher.start().side_effect = self.answer
        self.addCleanup(patcher.stop)

    def answer(self, _settings, endpoint, payload, **_kwargs):
        if endpoint.endswith("nearby"):
            row = {"address": ADDRESS, "name": "PicPak 33:9E", "kind": "studio", "rssi": -60, **self.advert}
            return {"service_response": {"screens": [row]}}
        self.sent.append((endpoint, payload))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def connect(self, **payload):
        return self.client.post(f"/api/devices/discovered/{ADDRESS}/wifi", json={"code": CODE, **payload})

    def call_in(self):
        body = {"device_id": "picpak-00339e", "mac": ADDRESS, "kind": "picpak_studio", "fw_version": "0.1.0"}
        return self.lan.post("/api/v1/device/discover", json=body).json()

    def kinds(self):
        rows = self.client.get("/api/devices/discovered").json()
        return [(r["kind"], r["already_added"]) for r in rows]

    def test_from_setup_to_a_screen(self):
        self.assertEqual(self.kinds(), [("studio", False)])
        reply = self.connect(ssid="Home", password=PASSWORD, server="http://192.0.2.5:8766")
        self.assertEqual(reply.json(), {"connected": True})
        self.assertEqual(self.sent[0][0], "eink_studio/frame_setup")  # not a service: those can be recorded
        self.assertEqual(self.sent[0][1]["address"], ADDRESS)
        for path in self.settings.data_dir.rglob("*"):
            if path.is_file():
                self.assertNotIn(PASSWORD.encode(), path.read_bytes(), path)
        self.assertFalse(self.call_in()["registered"])
        self.assertEqual(self.kinds(), [("wifi", False)])  # once, although Bluetooth still lists it
        body = {"kind": "wifi", "discovery_token": "wifi:" + ADDRESS, "name": "Wall"}
        self.assertEqual(self.client.post("/api/devices", json=body).status_code, 201)
        key = self.call_in()["device_token"]
        self.lan.get("/api/v1/device/picpak-00339e/frame", headers={"Authorization": "Bearer " + key})
        self.assertFalse(self.call_in()["registered"])  # the key was used, so no second one by itself
        self.connect(ssid="Other", password=PASSWORD, server="http://192.0.2.5:8766")
        self.assertTrue(self.call_in()["registered"])  # but it is after a new setup with the code

    def test_a_frame_that_works_again_is_not_found_anymore(self):
        """Home Assistant remembers an advertisement for minutes; a later visit over Wi-Fi says setup is over."""
        self.call_in()
        body = {"kind": "wifi", "discovery_token": "wifi:" + ADDRESS, "name": "Wall"}
        self.client.post("/api/devices", json=body)
        headers = {"Authorization": "Bearer " + self.call_in()["device_token"]}
        report = {"battery_pct": 80, "rssi": -50, "fw_version": "0.1.5"}
        reply = self.lan.post("/api/v1/device/picpak-00339e/status", json=report, headers=headers)
        self.assertEqual(reply.status_code, 200)
        self.advert = {"ago": 240.0}
        self.assertEqual(self.kinds(), [])
        self.advert = {"ago": 0.0}  # its button was held after that visit: it can be moved to another network
        self.assertEqual(self.kinds(), [("studio", True)])
        self.advert = {}  # the integration is older than the app until Home Assistant restarts
        self.assertEqual(self.kinds(), [("studio", True)])

    def test_errors_reach_the_user_without_the_password(self):
        self.reply = {"error": "That is not the code on the frame.", "field": "code"}
        self.assertEqual(self.connect().json()["field"], "code")
        self.reply = HTTPException(404, "Home Assistant rejected the request")
        reply = self.connect(ssid="Home", password=PASSWORD, server="http://192.0.2.5:8766")
        self.assertEqual(reply.status_code, 502)
        self.assertIn("Restart Home Assistant", reply.text)
        self.assertNotIn(PASSWORD, reply.text)
        for bad in ({"password": 5}, {"extra": "x"}):
            reply = self.connect(**bad)
            self.assertEqual(reply.status_code, 422)


if __name__ == "__main__":
    unittest.main()
