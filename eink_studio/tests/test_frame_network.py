"""A second network and address for when the first ones change, and restarts a frame did not ask for."""

import json
import re
import stat
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).resolve().parent)]
from eink_studio import activity, frame_network, wifi_frames  # noqa: E402
from eink_studio.devices import get_device  # noqa: E402
from test_wifi_frames import MAC, Frame, Paired  # noqa: E402

NAME = "http://" + "a1" * 16 + ".local:8766"


class NewNetwork(Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.screen = self.add()
        self.frame.wake()
        self.key = X25519PrivateKey.generate()

    def report(self, version="0.1.15", **more):
        body = {"fw_version": version, "double_press": True, "battery_pct": 61, "rssi": -58, **more}
        reply = self.lan.post(f"/api/v1/device/{self.frame.id}/status", json=body, headers=self.frame.auth())
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def public(self):
        return self.key.public_key().public_bytes_raw()

    def open(self, box):
        secret = wifi_frames.secret_for(self.settings, MAC)[1]
        theirs, sealed = bytes.fromhex(box)[:32], bytes.fromhex(box)[32:]
        both = self.key.exchange(X25519PublicKey.from_public_bytes(theirs)) + secret
        key = HKDF(hashes.SHA256(), 32, salt=theirs + self.public(), info=frame_network.INFO).derive(both)
        return json.loads(AESGCM(key).decrypt(bytes(12), sealed, None))

    def give(self, ssid="Thuis 5G", password="nieuw-wachtwoord"):
        reply = self.client.put("/api/settings/frame-network", json={"ssid": ssid, "password": password})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def test_from_the_settings_to_the_frame(self):
        given = self.give()
        self.assertNotIn("nieuw-wachtwoord", json.dumps(given))
        self.assertEqual([s["state"] for s in given["screens"]], ["needs_update"])  # until it says otherwise
        path = self.settings.data_dir / "frame-network.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

        first = self.report()
        network = first["config"]["network"]
        self.assertEqual(set(network), {"id"})  # there is no key yet to seal it with
        self.assertEqual(first["next_poll_s"], 60)
        self.assertGreater(self.report()["next_poll_s"], 60, "asks only once to come back soon")

        second = self.report(net_key=self.public().hex())
        self.assertEqual(
            self.open(second["config"]["network"]["box"]),
            {"ssid": "Thuis 5G", "password": "nieuw-wachtwoord"},
        )
        self.assertNotIn("nieuw-wachtwoord", json.dumps(second))
        self.assertIn("nieuw-wachtwoord", path.read_text())

        third = self.report(net_spare=network["id"])
        self.assertNotIn("network", third["config"])
        self.assertNotIn("nieuw-wachtwoord", path.read_text(), "every frame has it, so the app forgets it")
        self.assertEqual(
            self.client.get("/api/settings/frame-network").json()["screens"][0]["state"], "has_it"
        )
        self.report(net=network["id"])
        now = self.client.get("/api/settings/frame-network").json()
        self.assertEqual((now["ssid"], now["screens"][0]["state"]), ("Thuis 5G", "in_use"))

        self.assertEqual(self.client.delete("/api/settings/frame-network").status_code, 204)
        self.assertIsNone(self.client.get("/api/settings/frame-network").json()["ssid"])

    def test_the_password_stays_until_the_last_frame_has_it(self):
        other = "02:00:00:00:44:AF"
        Frame(self.lan, mac=other).wake()
        self.client.post(
            "/api/devices", json={"kind": "wifi", "discovery_token": "wifi:" + other, "name": "Hall"}
        )
        self.give()
        network = self.report()["config"]["network"]["id"]
        self.report(net_spare=network)
        path = self.settings.data_dir / "frame-network.json"
        self.assertIn("password", path.read_text())
        states = {s["state"] for s in self.client.get("/api/settings/frame-network").json()["screens"]}
        self.assertEqual(states, {"has_it", "needs_update"})

    def test_older_firmware_hears_nothing_of_it(self):
        self.give()
        self.client.get(
            "/api/devices", headers={"X-EInk-Studio-Integration": "1", "X-EInk-Studio-Frames": NAME}
        )
        config = self.report(version="0.1.14")["config"]
        self.assertFalse({"network", "server"} & set(config))

    def test_what_a_frame_cannot_use_is_refused(self):
        for ssid, password in (
            ("", "nieuw-wachtwoord"),
            ("x" * 33, "nieuw-wachtwoord"),
            ("Thuis", "kort"),
            ("Thuis", "x" * 65),
            ("Thuis\n", "nieuw-wachtwoord"),
            (None, None),
        ):
            reply = self.client.put("/api/settings/frame-network", json={"ssid": ssid, "password": password})
            self.assertEqual(reply.status_code, 422, (ssid, password))
        self.assertEqual(self.give(password="")["ssid"], "Thuis 5G")  # an open network

    def test_a_strange_key_is_no_reason_to_fail(self):
        self.give()
        for key in ("00" * 32, "01" + "00" * 31, "zz" * 32, 5, "aa"):
            self.assertNotIn("box", self.report(net_key=key)["config"]["network"], key)

    def test_home_assistant_tells_where_it_can_always_be_found(self):
        self.assertNotIn("server", self.report()["config"])
        for wrong in ("http://192.168.1.9:8766", "http://evil.example:8766", "nonsense"):
            self.client.get(
                "/api/devices", headers={"X-EInk-Studio-Integration": "1", "X-EInk-Studio-Frames": wrong}
            )
        self.assertNotIn("server", self.report()["config"])
        self.client.get(
            "/api/devices", headers={"X-EInk-Studio-Integration": "1", "X-EInk-Studio-Frames": NAME}
        )
        self.assertEqual(self.report()["config"]["server"], NAME)

    def test_the_answer_fits_in_the_frame(self):
        """JSON_MAX in app_link.c."""
        room = int(
            re.search(
                r"#define JSON_MAX (\d+)",
                (Path(__file__).resolve().parents[2] / "firmware/picpak/main/app_link.c").read_text(),
            )[1]
        )
        self.client.get(
            "/api/devices", headers={"X-EInk-Studio-Integration": "1", "X-EInk-Studio-Frames": NAME}
        )
        self.give("w" * 32, '"' * 63)
        answer = self.report(net_key=self.public().hex())
        update = {"version": "10.10.10", "size": 1400000, "sha256": "a" * 64, "signature": "b" * 144}
        self.assertLess(len(json.dumps({**answer, "update": update})), room)
        self.assertEqual(self.open(answer["config"]["network"]["box"])["password"], '"' * 63)


class Restarts(Paired, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.screen = self.add()
        self.frame.wake()

    def report(self, **more):
        body = {"fw_version": "0.1.15", "battery_pct": 61, **more}
        reply = self.lan.post(f"/api/v1/device/{self.frame.id}/status", json=body, headers=self.frame.auth())
        self.assertEqual(reply.status_code, 200, reply.text)

    def test_a_restart_is_kept_and_shown(self):
        self.report(awake_ms=4210)
        self.assertEqual(get_device(self.settings, self.screen).get("restarts"), [])
        self.report(crash={"why": "power", "doing": "draw", "times": 2})
        self.report()
        row = get_device(self.settings, self.screen)["restarts"]
        self.assertEqual(
            [(r["why"], r["doing"], r["times"], r["version"]) for r in row], [("power", "draw", 2, "0.1.15")]
        )
        self.assertLess(
            datetime.now(timezone.utc) - datetime.fromisoformat(row[0]["at"]), timedelta(minutes=1)
        )
        self.assertEqual(get_device(self.settings, self.screen)["awake_ms"], 4210)
        lines = [e for e in activity.read(self.settings, self.screen) if e["kind"] == "restarted"]
        self.assertEqual(len(lines), 1)

    def test_only_words_we_know(self):
        for crash in ({"why": "<b>", "doing": 7, "times": -1}, {}):
            self.report(crash=crash)
        self.report(crash="panic")
        rows = get_device(self.settings, self.screen)["restarts"]
        self.assertEqual([(r["why"], r["doing"], r["times"]) for r in rows], [("unknown", "unknown", 1)] * 2)

    def test_only_the_last_ones(self):
        for _ in range(14):
            self.report(crash={"why": "panic", "doing": "app", "times": 1})
        self.assertEqual(len(get_device(self.settings, self.screen)["restarts"]), 10)


if __name__ == "__main__":
    unittest.main()
