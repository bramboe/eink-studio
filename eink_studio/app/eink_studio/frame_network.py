"""Where a frame finds the app when something at home changes.

A frame remembers the network and the address from when it was set up. When either changes it would be lost, so the app
hands out a second one of each while the frame can still be reached. The frame uses them only when the first ones fail.

- The address is the name under which Home Assistant answers on the home network. That stays the same when its number
  changes. The integration tells it, so there is nothing to fill in.
- The network is what someone types in the settings. Its password goes to each frame sealed with a key pair of that
  frame, so nobody else on the network can read along, and the app forgets it once every frame has it.
"""

from __future__ import annotations

import json
import os
import re
import secrets

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import wifi_frames
from .config import Settings
from .devices import list_devices
from .frame_updates import numbers
from .storage import _read_json, transaction, write_json

SINCE = (0, 1, 15)
INFO = b"eink-studio network 1"
_NETWORK, _ADDRESS = "frame-network.json", "frame-address.json"
_BY_NAME = re.compile(r"http://[0-9a-f]{32}\.local:\d{1,5}")
_ID = re.compile(r"[0-9a-f]{8}")


def able(device: dict) -> bool:
    """Its firmware knows both. The firmware by varanu5 has higher numbers, but does not report a double press."""
    version = numbers((device.get("firmware") or {}).get("version"))
    ours = wifi_frames.is_wifi_frame(device) and device.get("double_press") is True
    return ours and version is not None and version >= SINCE


# ---- the address ----


def note_address(settings: Settings, address: str) -> None:
    """The integration says under which name its Home Assistant answers."""
    if _BY_NAME.fullmatch(address) and address != spare_address(settings):
        write_json(settings.data_dir / _ADDRESS, {"url": address})


def spare_address(settings: Settings) -> str | None:
    kept = _read_json(settings.data_dir / _ADDRESS, None)
    url = kept.get("url") if isinstance(kept, dict) else None
    return url if isinstance(url, str) and _BY_NAME.fullmatch(url) else None


# ---- the network ----


def clean(ssid, password) -> tuple[str, str]:
    """ValueError, with what to do, for something a frame cannot use."""
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32 or re.search(r"[\x00-\x1f]", ssid):
        raise ValueError("Enter the name of the network, at most 32 characters")
    if not isinstance(password, str) or re.search(r"[\x00-\x1f]", password):
        raise ValueError("Enter the password of the network")
    size = len(password.encode())
    if size and not 8 <= size <= 63 and not re.fullmatch(r"[0-9a-fA-F]{64}", password):
        raise ValueError("A Wi-Fi password has 8 to 63 characters")
    return ssid, password


def _read(settings: Settings) -> dict | None:
    kept = _read_json(settings.data_dir / _NETWORK, None)
    return kept if isinstance(kept, dict) and _ID.fullmatch(str(kept.get("id"))) else None


def _write(settings: Settings, value: dict) -> None:
    write_json(settings.data_dir / _NETWORK, value)
    os.chmod(settings.data_dir / _NETWORK, 0o600)


@transaction(_NETWORK)
def save(settings: Settings, ssid, password) -> None:
    ssid, password = clean(ssid, password)
    _write(settings, {"id": secrets.token_hex(4), "ssid": ssid, "password": password})


def forget(settings: Settings) -> None:
    (settings.data_dir / _NETWORK).unlink(missing_ok=True)


def _state(device: dict, network_id: str) -> str:
    has = device.get("network") or {}
    if has.get("used") == network_id:
        return "in_use"
    if has.get("spare") == network_id:
        return "has_it"
    return "waiting" if able(device) else "needs_update"


def _frames(settings: Settings) -> list[dict]:
    return [d for d in list_devices(settings) if wifi_frames.is_wifi_frame(d) and not d.get("removing")]


def overview(settings: Settings) -> dict:
    """For the settings page. The password never leaves the app this way."""
    kept, frames = _read(settings), _frames(settings)
    return {
        "ssid": kept["ssid"] if kept else None,
        "frames": len(frames),
        "screens": [
            {
                "id": d["id"],
                "name": d["name"],
                "state": _state(d, kept["id"]),
                "next_checkin": d.get("next_checkin"),
            }
            for d in frames
        ]
        if kept
        else [],
    }


def seal(secret: bytes, frame_key: bytes, network: dict) -> bytes:
    """`secret`: what the app and the frame both know. main/network_box.c in the firmware opens it."""
    mine = X25519PrivateKey.generate()
    public = mine.public_key().public_bytes_raw()
    both = mine.exchange(X25519PublicKey.from_public_bytes(frame_key)) + secret
    key = HKDF(hashes.SHA256(), 32, salt=public + frame_key, info=INFO).derive(both)
    text = json.dumps(network, ensure_ascii=False, separators=(",", ":")).encode()
    return public + AESGCM(key).encrypt(bytes(12), text, None)  # this key seals nothing else


def reported(report: dict) -> dict:
    """Which of our networks the frame has, by the names the app gave them."""
    names = {"used": report.get("net"), "spare": report.get("net_spare")}
    return {k: v for k, v in names.items() if isinstance(v, str) and _ID.fullmatch(v)}


def wishes(settings: Settings, device: dict, report: dict) -> dict:
    """What this frame should know, for the answer to its report. `device` already has that report."""
    if not able(device):
        return {}
    out, address, kept = {}, spare_address(settings), _read(settings)
    if address:
        out["server"] = address
    if kept and "password" in kept and _state(device, kept["id"]) == "waiting":
        out["network"] = {"id": kept["id"]}  # the frame then makes the key for the box
        found = wifi_frames.secret_for(settings, (device.get("wifi") or {}).get("mac") or "")
        key = report.get("net_key")
        if found and found[0] == device["id"] and isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key):
            text = {"ssid": kept["ssid"], "password": kept["password"]}
            try:
                out["network"]["box"] = seal(found[1], bytes.fromhex(key), text).hex()
            except ValueError:
                pass  # a key that makes the outcome known
    return out


@transaction(_NETWORK)
def forget_password(settings: Settings) -> None:
    """Every frame has it, so the app has no use for it any more."""
    kept = _read(settings)
    if not kept or "password" not in kept:
        return
    states = {_state(d, kept["id"]) for d in _frames(settings)}
    if states and states <= {"in_use", "has_it"}:
        _write(settings, {"id": kept["id"], "ssid": kept["ssid"]})
