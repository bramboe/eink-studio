"""The app's side of the encrypted setup of a frame: SRP6a with the code on its screen, then AES-GCM.

ESP-IDF's "protocomm security 2", written out here because it needs only two small messages. No Home Assistant
imports, so it can be tested by itself. docs/Setup protocol.md describes the whole exchange.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

USERNAME = b"eink-studio"
SIZE = 384
# The 3072-bit group of RFC 5054 (RFC 3526, group 15), generator 5.
PRIME = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
    "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A0864D87602733EC86A64521F2B18177B200C"
    "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB3143DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF",
    16,
)
GENERATOR = 5


class SetupError(ValueError):
    """The other side did not follow the protocol, or does not know the code."""


def digest(*parts: bytes) -> bytes:
    return hashlib.sha512(b"".join(parts)).digest()


def short(number: int) -> bytes:
    """Without leading zeros, the way the frame's library writes numbers."""
    return number.to_bytes((number.bit_length() + 7) // 8, "big")


def padded(number: int) -> bytes:
    return number.to_bytes(SIZE, "big")


def number(data: bytes) -> int:
    return int.from_bytes(data, "big")


MULTIPLIER = number(digest(padded(PRIME), padded(GENERATOR)))
GROUP = bytes(a ^ b for a, b in zip(digest(padded(PRIME)), digest(padded(GENERATOR))))


# --- The few bits of protocol buffers in use: numbers and byte strings, nested.
def _varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    return bytes(out) + bytes([value])


def pack(fields: list[tuple[int, int | bytes]]) -> bytes:
    out = b""
    for field, value in fields:
        if isinstance(value, bytes):
            out += _varint(field << 3 | 2) + _varint(len(value)) + value
        elif value:  # zero is the default and left out
            out += _varint(field << 3) + _varint(value)
    return out


def unpack(data: bytes) -> dict[int, int | bytes]:
    fields: dict[int, int | bytes] = {}
    at = 0

    def varint() -> int:
        nonlocal at
        value = shift = 0
        while True:
            if at >= len(data) or shift > 63:
                raise SetupError("Unreadable answer")
            byte = data[at]
            at += 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                return value

    while at < len(data):
        key = varint()
        value: int | bytes = varint()
        if key & 7 == 2:
            end = at + value
            if end > len(data):
                raise SetupError("Unreadable answer")
            value, at = data[at:end], end
        elif key & 7:
            raise SetupError("Unreadable answer")
        fields[key >> 3] = value
    return fields


def message(kind: int, fields: list[tuple[int, int | bytes]]) -> bytes:
    """SessionData{sec_ver: 2, sec2: Sec2Payload{msg: kind, <20 + kind>: fields}}"""
    return pack([(2, 2), (12, pack([(1, kind), (20 + kind, pack(fields))]))])


def read_message(data: bytes, kind: int) -> dict[int, int | bytes]:
    outer = unpack(data)
    inner = unpack(outer[12]) if outer.get(2) == 2 and isinstance(outer.get(12), bytes) else {}
    body = inner.get(20 + kind)
    if inner.get(1, 0) != kind or not isinstance(body, bytes):
        raise SetupError("Unexpected answer")
    fields = unpack(body)
    if fields.get(1, 0):
        raise SetupError("The frame refused")
    return fields


def _bytes(fields: dict, key: int, sizes: range) -> bytes:
    value = fields.get(key)
    if not isinstance(value, bytes) or len(value) not in sizes:
        raise SetupError("Unexpected answer")
    return value


class SecureSession:
    """hello() -> frame -> prove() -> frame -> finish(); after that encrypt() and decrypt(), strictly in turn."""

    def __init__(self, code: str) -> None:
        self._code = code.encode("ascii")
        while True:
            self._secret = secrets.randbits(256) | 1 << 255
            self._public = pow(GENERATOR, self._secret, PRIME)
            if self._public >> (8 * (SIZE - 1)):  # the frame wants exactly 384 bytes
                break
        self._key = self._expected = b""
        self._cipher: AESGCM | None = None
        self._nonce = b""
        self._count = 0

    def hello(self) -> bytes:
        return message(0, [(1, USERNAME), (2, padded(self._public))])

    def prove(self, answer: bytes) -> bytes:
        fields = read_message(answer, 1)
        theirs, salt = _bytes(fields, 2, range(1, SIZE + 1)), _bytes(fields, 3, range(8, 65))
        public = number(theirs)
        if public % PRIME == 0:
            raise SetupError("Unexpected answer")
        scramble = number(digest(padded(self._public), theirs.rjust(SIZE, b"\0")))
        x = number(digest(salt, digest(USERNAME, b":", self._code)))
        base = (public - MULTIPLIER * pow(GENERATOR, x, PRIME)) % PRIME
        self._key = digest(short(pow(base, self._secret + scramble * x, PRIME)))
        ours = padded(self._public)
        proof = digest(GROUP, digest(USERNAME), salt, ours, theirs, self._key)
        self._expected = digest(ours, proof, self._key)
        return message(2, [(1, proof)])

    def finish(self, answer: bytes) -> None:
        fields = read_message(answer, 3)
        if not self._expected or not hmac.compare_digest(_bytes(fields, 2, range(64, 65)), self._expected):
            raise SetupError("This is not the frame that shows the code")
        nonce = _bytes(fields, 3, range(12, 13))
        self._nonce, self._count = nonce[:8], number(nonce[8:])
        self._cipher = AESGCM(self._key[:32])

    def _next_nonce(self) -> bytes:
        if self._cipher is None or self._count >= 0xFFFFFFFF:
            raise SetupError("No session")
        nonce = self._nonce + self._count.to_bytes(4, "big")
        self._count += 1
        return nonce

    def encrypt(self, data: bytes) -> bytes:
        nonce = self._next_nonce()
        return self._cipher.encrypt(nonce, data, None)

    def decrypt(self, data: bytes) -> bytes:
        nonce = self._next_nonce()
        try:
            return self._cipher.decrypt(nonce, data, None)
        except InvalidTag as err:
            raise SetupError("Unreadable answer") from err


# --- What is said inside the session: small JSON objects.
def encode_join(ssid: str, password: str, server: str) -> bytes:
    request = {"op": "join", "ssid": ssid, "password": password, "server": server}
    return json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode()


def read_answer(data: bytes) -> dict:
    """The frame's answer with only the known fields, each of the right type."""
    try:
        raw = json.loads(data)
    except ValueError as err:
        raise SetupError("Unreadable answer") from err
    if not isinstance(raw, dict) or not isinstance(raw.get("step"), str):
        raise SetupError("Unreadable answer")
    networks = [
        {"ssid": row[0], "rssi": row[1], "secure": bool(row[2])}
        for row in raw.get("networks") or []
        if isinstance(row, list) and len(row) == 3 and isinstance(row[0], str) and isinstance(row[1], int)
    ]
    text = {
        key: raw[key] if isinstance(raw.get(key), str) else None for key in ("error", "refused", "version")
    }
    battery = raw.get("battery")
    return {
        "step": raw["step"],
        "networks": networks,
        "battery": battery if type(battery) is int and 0 <= battery <= 100 else None,
        **text,
    }


def problem_with(answer: dict, server: str) -> tuple[str, str | None]:
    """What went wrong, in words, and the field to look at."""
    return {
        "password": ("The frame could not log in to this network. Check the password.", "password"),
        "network": ("Check the network name and password. A password has at least 8 characters.", "password"),
        "not_found": (
            "The frame cannot find this network. It needs a 2.4 GHz network with WPA2 or newer.",
            "ssid",
        ),
        "wifi": (
            "The frame could not connect to this network. Try again, or move it closer to the router.",
            None,
        ),
        "app": (
            f"The frame is on Wi-Fi, but E-Ink Studio did not answer at {server}. Check the address.",
            "server",
        ),
        "server": ("Enter the address as http://, the address and :8766.", "server"),
        "busy": ("This frame is still busy with the previous step. Wait a moment.", None),
    }.get(
        answer["refused"] or answer["error"] or "", ("The frame could not finish this step. Try again.", None)
    )
