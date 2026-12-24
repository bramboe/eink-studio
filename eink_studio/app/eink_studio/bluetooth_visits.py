"""Check-ins over Bluetooth, for frames that cannot reach the app over Wi-Fi or should not use it.

Home Assistant and its Bluetooth proxies only carry sealed packets: the key is the one the frame got when it was
added, and only the app and that frame have it. docs/Bluetooth check-in.md describes the messages. Each visit has
keys of its own, made from numbers both sides just thought up, so an old packet is worth nothing.
"""

from __future__ import annotations

import json
import secrets
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import wifi_frames
from .config import Settings

HELLO = b"EB\x01"
HELLO_SIZE = len(HELLO) + 6 + 16
INFO = b"eink-studio bluetooth 1"
REPORT_MAX = 480
OPEN_FOR = 90
MAX_OPEN = 32
# Each key seals one message only, so the nonce does not have to differ.
_ONCE = bytes(12)


class VisitRefused(Exception):
    """Not a frame of ours, or not in the right order."""


def keys_for(secret: bytes, mac: bytes, theirs: bytes, ours: bytes) -> tuple[AESGCM, AESGCM]:
    """(what the frame seals with, what the app seals with)"""
    both = HKDF(hashes.SHA256(), 64, salt=theirs + ours, info=INFO + mac).derive(secret)
    return AESGCM(both[:32]), AESGCM(both[32:])


def pack(answer: dict, image: bytes) -> bytes:
    text = json.dumps(answer, separators=(",", ":")).encode()
    return len(text).to_bytes(2, "big") + text + image


class Visits:
    def __init__(self, settings: Settings, visit, delivered) -> None:
        """`visit(device_id, report)` gives (answer, image, what to remember once the frame has it)."""
        self._settings, self._visit, self._delivered = settings, visit, delivered
        self._open: dict[str, dict] = {}

    def begin(self, hello: bytes) -> dict:
        now = time.monotonic()
        self._open = {k: v for k, v in self._open.items() if v["until"] > now}
        if len(hello) != HELLO_SIZE or not hello.startswith(HELLO):
            raise VisitRefused("This is not a frame that checks in")
        mac, theirs = hello[3:9], hello[9:]
        found = wifi_frames.secret_for(self._settings, ":".join(f"{b:02X}" for b in mac))
        if found is None or len(self._open) >= MAX_OPEN:
            raise VisitRefused("This frame is not in the app")
        ours, name = secrets.token_bytes(16), secrets.token_urlsafe(16)
        frame_key, app_key = keys_for(found[1], mac, theirs, ours)
        self._open[name] = {
            "device": found[0],
            "frame_key": frame_key,
            "app_key": app_key,
            "until": now + OPEN_FOR,
        }
        return {"visit": name, "data": ours}

    def _take(self, name) -> dict:
        row = self._open.pop(name, None) if isinstance(name, str) else None
        if row is None or row["until"] < time.monotonic():
            raise VisitRefused("This visit is over")
        return row

    async def report(self, name, sealed: bytes, rssi: int | None) -> dict:
        row = self._take(name)
        if "app_key" not in row or len(sealed) > REPORT_MAX:
            raise VisitRefused("This visit is over")
        try:
            report = json.loads(row["frame_key"].decrypt(_ONCE, sealed, None))
        except (InvalidTag, ValueError) as err:
            raise VisitRefused("The frame does not have the key of this screen") from err
        if not isinstance(report, dict):
            raise VisitRefused("The frame sent something else than a report")
        answer, image, remember = await self._visit(row["device"], {**report, "rssi": rssi})
        self._open[name] = {"device": row["device"], "remember": remember, "until": row["until"]}
        return {"visit": name, "data": row["app_key"].encrypt(_ONCE, pack(answer, image), None)}

    def done(self, name) -> dict:
        """The frame has checked and kept the answer."""
        row = self._take(name)
        if "remember" not in row:
            raise VisitRefused("This visit is over")
        self._delivered(row["device"], row["remember"])
        return {"visit": None, "data": b""}
