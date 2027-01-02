"""PicPaks that fetch their own images over Wi-Fi.

They run the firmware in firmware/picpak; docs/Decisions.md, items 15 and 16, have the details.
A frame announces itself, waits until it is added in the app, and then gets a key of its own. The app keeps
only a hash of that key, which also seals its visits over Bluetooth (bluetooth_visits.py), so the hash is a
secret too. Keys live in their own file, so they never travel along with the screen list.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from .config import Settings
from .storage import _read_json as _read, transaction, write_json as _write

MODE = "wifi"
# Our own firmware, and the one by varanu5 that its hardware side is based on.
KINDS = {"picpak_studio", "picpak_client"}
SEEN_FOR = 1800  # a frame that has not called for this long is no longer "nearby"
MAX_SEEN = 20
NEW_FOR = 900  # seconds that a frame counts as just set up, or just pressed
SOON, SELDOM = 60, 900  # how often it calls while it is new, and after that
SLEEP_MIN, SLEEP_MAX = 60, 7 * 86400
_ID = re.compile(r"[a-z][a-z0-9_-]{1,31}")
_FILE = "frame-keys.json"


def valid_mac(value) -> str | None:
    text = value.strip().upper() if isinstance(value, str) else ""
    return text if re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", text) else None


def valid_serial(value) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[0-9A-Za-z]{1,30}", value) else None


def is_wifi_frame(device: dict) -> bool:
    return (device.get("firmware") or {}).get("mode") == MODE


class Waiting:
    """Frames that called but are not added yet. In memory only: they call again by themselves."""

    def __init__(self) -> None:
        self._seen: dict[str, dict] = {}

    def note(self, mac: str, frame_id: str, version: str, serial: str | None = None) -> int:
        """Remember this frame and say after how many seconds it should ask again."""
        self._forget_old()
        now = time.monotonic()
        row = self._seen.get(mac)
        if row is None:
            if len(self._seen) >= MAX_SEEN:
                return SELDOM
            row = self._seen[mac] = {"since": now}
        elif row["told"] == SELDOM and now - row["last"] < SELDOM / 2:
            row["since"] = now  # long before its time, so someone pressed its button
        row.update(last=now, id=frame_id, version=version, serial=serial)
        # Quick while someone is probably waiting for it, then sparing with the battery.
        row["told"] = SOON if now - row["since"] < NEW_FOR else SELDOM
        return row["told"]

    def get(self, mac: str) -> dict | None:
        self._forget_old()
        return self._seen.get(mac)

    def new(self) -> list[tuple[str, float]]:
        """Frames that were set up or pressed a short while ago, and when that was; the last one first."""
        self._forget_old()
        now = time.monotonic()
        found = [(mac, row["since"]) for mac, row in self._seen.items() if now - row["since"] < NEW_FOR]
        return sorted(found, key=lambda one: one[1], reverse=True)

    def rows(self) -> list[dict]:
        self._forget_old()
        now = time.monotonic()
        return [
            {
                "mac": mac,
                "id": row["id"],
                "version": row["version"],
                "serial": row["serial"],
                "ago": now - row["last"],
            }
            for mac, row in self._seen.items()
        ]

    def drop(self, mac: str) -> None:
        self._seen.pop(mac, None)

    def _forget_old(self) -> None:
        limit = time.monotonic() - SEEN_FOR
        self._seen = {mac: row for mac, row in self._seen.items() if row["last"] > limit}


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@transaction(_FILE)
def link(settings: Settings, device_id: str, mac: str, wanted_id: str) -> str:
    """Let this frame have a key when it next calls. Returns the name it goes by in its requests."""
    path = settings.data_dir / _FILE
    keys = {k: v for k, v in _read(path, {}).items() if k != device_id and v["mac"] != mac}
    frame_id = wanted_id if isinstance(wanted_id, str) and _ID.fullmatch(wanted_id) else ""
    if not frame_id or any(v["id"] == frame_id for v in keys.values()):
        frame_id = "picpak-" + mac.replace(":", "").lower()
    keys[device_id] = {"mac": mac, "id": frame_id, "hash": None, "open": True}
    _write(path, keys)
    return frame_id


@transaction(_FILE)
def unlink(settings: Settings, device_id: str) -> None:
    path = settings.data_dir / _FILE
    keys = _read(path, {})
    if keys.pop(device_id, None) is not None:
        _write(path, keys)


@transaction(_FILE)
def allow_again(settings: Settings, device_id: str) -> bool:
    """A frame that lost its key may have a new one. Only after someone said so in the app."""
    path = settings.data_dir / _FILE
    keys = _read(path, {})
    if device_id not in keys:
        return False
    keys[device_id]["open"] = True
    _write(path, keys)
    return True


@transaction(_FILE)
def hand_out_key(settings: Settings, mac: str) -> tuple[str, str] | None:
    """A fresh key for a frame that was added and has not used one yet: (frame id, key)."""
    path = settings.data_dir / _FILE
    keys = _read(path, {})
    row = next((v for v in keys.values() if v["mac"] == mac), None)
    if row is None or not row["open"]:
        return None
    key = secrets.token_urlsafe(32)
    row["hash"] = _hash(key)
    _write(path, keys)
    return row["id"], key


@transaction(_FILE)
def device_for_key(settings: Settings, frame_id: str, key: str) -> str | None:
    """The screen this key belongs to. Its first use closes the pairing."""
    if not key:
        return None
    path = settings.data_dir / _FILE
    keys = _read(path, {})
    given = _hash(key)
    for device_id, row in keys.items():
        if row["id"] == frame_id and row["hash"] and hmac.compare_digest(row["hash"], given):
            if row["open"]:
                row["open"] = False
                _write(path, keys)
            return device_id
    return None


def is_linked(settings: Settings, mac: str) -> bool:
    """A screen in the app has this frame."""
    return any(row["mac"] == mac for row in _read(settings.data_dir / _FILE, {}).values())


def secret_for(settings: Settings, mac: str) -> tuple[str, bytes] | None:
    """The screen of this frame and what both know, to seal a visit over Bluetooth with."""
    for device_id, row in _read(settings.data_dir / _FILE, {}).items():
        if row["mac"] == mac and row["hash"]:
            return device_id, bytes.fromhex(row["hash"])
    return None


def later(wait: float) -> int:
    """What to tell a frame that should do something after `wait` seconds: its clock is not exact, and too early is
    worse than a little late."""
    return int(wait + 10 + wait / 100)


# While nothing can change before then, a frame may sleep this many intervals, up to the next change.
STRETCH = 2


def next_wake(
    device_settings: dict,
    now: datetime | None = None,
    change: datetime | None = None,
    sure: bool = False,
    by_itself: bool = False,
) -> int:
    """Seconds until the frame should call again: its interval, or the end of the night when that is later.

    `change` is when the screen changes next, as far as the app knows: then it calls just after that. `sure`
    says that nothing can change the screen before then, so the visit in between is left out. A frame that goes on
    with its playlist `by_itself` can always leave it out when it is sure."""
    now = now or datetime.now()
    clock = now.timestamp()  # seconds that really pass, also in the nights the clock moves
    seconds = device_settings["checkin_minutes"] * 60
    wait = max(0, change.timestamp() - clock) if change else None
    if wait is not None and wait <= seconds * (STRETCH if sure else 1):
        seconds = later(wait)
    elif by_itself and sure:
        seconds *= STRETCH
    night = device_settings.get("night")
    if night:
        wake = datetime.fromtimestamp(clock + seconds, now.tzinfo)
        start, end = (datetime.strptime(night[k], "%H:%M").time() for k in ("from", "to"))
        inside = start <= wake.time() < end if start < end else wake.time() >= start or wake.time() < end
        if inside:
            morning = wake.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0, tzinfo=None)
            if morning <= wake.replace(tzinfo=None):
                morning += timedelta(days=1)
            morning = morning.replace(tzinfo=now.tzinfo)
            seconds = int(morning.timestamp() - clock)
    return max(SLEEP_MIN, min(SLEEP_MAX, seconds))


def expected_at(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()
