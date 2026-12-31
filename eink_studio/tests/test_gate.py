"""The process behind the frame port and what the app accepts from it. try_frame_port.sh tests the shielding."""

import asyncio
import base64
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx
from PIL import Image

APP = Path(__file__).resolve().parents[1] / "app"
sys.path[:0] = [str(APP), str(Path(__file__).parent)]

from eink_studio import frame_gate, gate  # noqa: E402
from eink_studio.__main__ import only_home_assistant  # noqa: E402
from test_wifi_frames import MAC, Frame  # noqa: E402


async def echo(scope, receive, send):
    body = (await receive())["body"]
    await send(
        {"type": "http.response.start", "status": 200, "headers": [(b"ETag", b'"1"'), (b"X-Extra", b"1")]}
    )
    await send({"type": "http.response.body", "body": scope["path"].encode() + body})


def asked(**changes):
    question = {"id": 1, "method": "GET", "path": "/", "query": "", "headers": {}, "body": ""}
    return json.dumps({**question, **changes}).encode()


class Checks(unittest.TestCase):
    def test_heads_that_are_refused(self):
        good = b"POST /api/v1/device/discover HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\n\r\n"
        self.assertEqual(frame_gate.parse_head(good)[4], 2)
        for bad in (
            b"GET / HTTP/2\r\n\r\n",
            b"GET http://supervisor/ HTTP/1.1\r\n\r\n",
            b"GET / HTTP/1.1\r\nHost : x\r\n\r\n",
            b"GET / HTTP/1.1\r\n folded\r\n\r\n",
            b"POST / HTTP/1.1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n",
            b"POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n",
            b"POST / HTTP/1.1\r\nContent-Length: -1\r\n\r\n",
            b"POST / HTTP/1.1\r\nContent-Length: 999999\r\n\r\n",
            "GET /é HTTP/1.1\r\n\r\n".encode(),
        ):
            with self.assertRaises(frame_gate.Refused, msg=bad):
                frame_gate.parse_head(bad)

    def test_the_app_does_not_trust_the_gate(self):
        reply = json.loads(asyncio.run(gate.answer(echo, asked())))
        self.assertEqual((reply["status"], reply["headers"]), (200, {"etag": '"1"'}))
        for bad in (
            b"no json",
            b"[1]",
            b"[" * 20000,
            asked(id="1"),
            asked(path="/api/devices"),
            asked(path="/api/v1/device/../../devices/frame"),
            asked(path="/\n"),
            asked(method="DELETE"),
            asked(query="a=%0a"),
            asked(headers={"x-eink-studio-integration": "1"}),
            asked(headers={"authorization": "Bearer a\r\nb"}),
            asked(headers=[]),
            asked(body="AA=="),
            asked(method="POST", path="/api/v1/device/discover", body=base64.b64encode(bytes(5000)).decode()),
        ):
            with self.assertLogs("eink_studio.gate", "WARNING"):
                self.assertIsNone(asyncio.run(gate.answer(echo, bad)), bad[:80])

    def test_only_home_assistant_reaches_the_app(self):
        async def ok(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async def status(client):
            sent = []

            async def send(message):
                sent.append(message)

            await only_home_assistant(ok)({"type": "http", "client": client}, None, send)
            return sent[0]["status"]

        for client, expected in (
            (("172.30.32.2", 1), 200),
            (("172.30.32.1", 1), 200),
            (("172.30.33.5", 1), 403),
            (("127.0.0.1", 1), 403),
            (None, 403),
        ):
            self.assertEqual(asyncio.run(status(client)), expected, client)


class Running(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ports = []
        for _ in range(2):
            with socket.socket() as free:
                free.bind(("127.0.0.1", 0))
                ports.append(free.getsockname()[1])
        self.port = ports[1]
        env = dict(os.environ, EINK_STUDIO_DATA_DIR=folder.name, PYTHONPATH=str(APP))
        env.pop("SUPERVISOR_TOKEN", None)
        command = [
            sys.executable,
            "-m",
            "eink_studio",
            "--port",
            str(ports[0]),
            "--frame-port",
            str(self.port),
        ]
        self.app = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.app.wait, 15)
        self.addCleanup(self.app.terminate)
        self.home = httpx.Client(base_url=f"http://127.0.0.1:{ports[0]}")
        self.lan = httpx.Client(base_url=f"http://127.0.0.1:{self.port}")
        self.addCleanup(self.home.close)
        self.addCleanup(self.lan.close)
        self.until(lambda: self.home.get("/api/health").status_code == 200)
        self.until(lambda: self.lan.get("/").status_code == 200)

    def until(self, true):
        for _ in range(150):
            try:
                if true():
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        self.fail("did not happen in time")

    def goes_on_by_itself(self, frame):
        """The turns of a playlist and their images get out too, but only for the frame itself."""
        screen = next(d for d in self.home.get("/api/devices").json() if d["name"] == "Wall")["id"]
        items = []
        for colour in ("red", "white"):
            picture = io.BytesIO()
            Image.new("RGB", (400, 300), colour).save(picture, "PNG")
            files = {"file": ("a.png", picture.getvalue(), "image/png")}
            items.append(self.home.post("/api/designs", data={"name": colour}, files=files).json()["id"])
        body = {"name": "Day", "design_ids": items, "interval_seconds": 3600, "target_device_ids": [screen]}
        self.assertEqual(self.home.post("/api/playlists", json=body).status_code, 201)
        home = f"/api/v1/device/{frame.id}"
        reply = self.lan.get(f"{home}/frame?ahead=1", headers=frame.auth())
        self.assertRegex(reply.headers["X-Ahead"], "^[0-9a-f]{8}$")
        turns = self.lan.get(f"{home}/ahead", headers=frame.auth()).content
        self.assertEqual((turns[0], len(turns)), (1, 8 + 21 * turns[1]))
        image = f"{home}/ahead/{turns[12:28].hex()}"
        self.assertEqual(len(self.lan.get(image, headers=frame.auth()).content), 30000)
        self.assertEqual(self.lan.get(image).status_code, 401)
        self.assertEqual(self.lan.get(f"{home}/ahead/index.json", headers=frame.auth()).status_code, 404)

    def test_a_frame_lives_through_the_gate(self):
        frame = Frame(self.lan)
        self.assertEqual(frame.wake(), "waiting")
        item = self.home.get("/api/designs").json()[0]["id"]
        body = {
            "kind": "wifi",
            "assignment": {"type": "item", "item_id": item},
            "discovery_token": "wifi:" + MAC,
            "name": "Wall",
        }
        self.assertEqual(self.home.post("/api/devices", json=body).status_code, 201)
        self.assertEqual(frame.wake(), 200)
        self.assertEqual(len(frame.panel), 30000)
        frame.tap("right")
        self.assertIn(frame.wake(), (200, 304))
        # Someone slow or silent does not keep others out.
        silent = [socket.create_connection(("127.0.0.1", self.port)) for _ in range(5)]
        self.assertIn(frame.wake(), (200, 304))
        for one in silent:
            one.close()
        self.goes_on_by_itself(frame)
        # And it comes back when it stops.
        if sys.platform != "win32":
            subprocess.run(["pkill", "-P", str(self.app.pid), "-f", "frame_gate.py"], check=True)
            self.until(lambda: self.lan.get("/").status_code == 200)
            self.assertIn(frame.wake(), (200, 304))


if __name__ == "__main__":
    unittest.main()
