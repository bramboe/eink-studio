"""Put E-Ink Studio firmware on a PicPak over USB, and its original firmware back.

The frame hangs on a USB port of the computer this app runs on. Its USB serial number is its own address, so
the right port is known without opening any other one: radios and other sticks are never touched.

Rules that keep a frame recoverable:
- nothing is written before a complete copy of the frame is on disk and the chip itself confirmed it;
- that copy is kept, and while an installation is unfinished it is never replaced;
- the parts that start the frame are written last, and everything is compared with the chip afterwards.
The chip's own loader is in read-only memory, so an interrupted write can always be done again.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .nvs_image import nvs_with_serial
from .storage import _read_json, write_json

_LOGGER = logging.getLogger("eink_studio.flasher")

FIRMWARE = Path(__file__).resolve().parent / "firmware"
FLASH_SIZE = 16 * 1024 * 1024
READ_PART = 256 * 1024  # small parts: a lost USB connection costs seconds, not the whole copy
WRITE_PART = 128 * 1024
CHECK_PART = 1024 * 1024
TABLE = 0x8000
NVS = 0x9000
APP = 0x20000
ESP_USB = (0x303A, 0x1001)  # the USB port built into the chip
STOCK_PARTS = {("nvs", 0x9000), ("ota_0", 0x50000), ("storage", 0x350000)}
UNFINISHED = ("writing", "restoring")
# Only for our own bootloader. The start of the original firmware must go back exactly as it was.
OUR_FLAGS = ("--flash-mode", "dio", "--flash-freq", "80m", "--flash-size", "16MB")
SIZE_FLAG = ("--flash-size", "16MB")


class FlashError(Exception):
    """Something the user can read and act on."""


def base_address(bluetooth: str) -> str:
    """The chip's own address: two below the one it uses for Bluetooth."""
    number = int(bluetooth.replace(":", ""), 16) - 2
    if number < 0:
        raise ValueError("Not a frame address")
    text = f"{number:012X}"
    return ":".join(text[i : i + 2] for i in range(0, 12, 2))


def bluetooth_address(base: str) -> str:
    text = f"{(int(base.replace(':', ''), 16) + 2) & 0xFFFFFFFFFFFF:012X}"
    return ":".join(text[i : i + 2] for i in range(0, 12, 2))


def usb_frames() -> dict[str, str]:
    """Chips on USB: {own address: port}. Reads what the system knows; opens nothing."""
    from serial.tools import list_ports

    found = {}
    for port in list_ports.comports():
        serial = str(port.serial_number or "").upper()
        if (port.vid, port.pid) == ESP_USB and re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", serial):
            found[serial] = port.device
    return found


def _esptool(args: list[str], timeout: int) -> tuple[int, str]:
    # Without this app's own environment: it holds the Home Assistant token.
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
    env["NO_COLOR"] = "1"
    try:
        done = subprocess.run(
            [sys.executable, "-m", "esptool", *args],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return 1, "No answer in time"
    return done.returncode, done.stdout + done.stderr


def partitions(table: bytes) -> set[tuple[str, int]]:
    rows = set()
    for at in range(0, len(table) - 31, 32):
        if table[at : at + 2] != b"\xaa\x50":
            break
        name = table[at + 12 : at + 28].split(b"\0")[0].decode("ascii", "replace")
        rows.add((name, int.from_bytes(table[at + 4 : at + 8], "little")))
    return rows


def serial_in(backup: bytes) -> str | None:
    """The serial number in the settings of the original firmware."""
    found = set(re.findall(rb'"serial_number"\s*:\s*"([0-9A-Za-z]{1,30})"', backup[0x9000:0x49000]))
    return found.pop().decode() if len(found) == 1 else None


def bundled_firmware(folder: Path = FIRMWARE) -> dict:
    """The firmware that comes with the app: {"version", "parts": {offset: bytes}}. Damaged files are refused."""
    manifest = _read_json(folder / "manifest.json", None)
    if not manifest:
        raise FlashError("This version of the app comes without frame firmware.")
    parts = {}
    for part in manifest["parts"]:
        data = (folder / part["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != part["sha256"]:
            raise FlashError("The firmware in the app is damaged. Install the app again.")
        parts[part["offset"]] = data
    found = {"version": manifest["version"], "parts": parts}
    signature = manifest.get("signature")
    if signature:
        app = found["app"] = parts[0x20000]
        found["update"] = {
            "version": manifest["version"],
            "size": len(app),
            "sha256": hashlib.sha256(app).hexdigest(),
            "signature": signature,
        }
    return found


def signed_text(version: str, app: bytes) -> bytes:
    """What the signature is made over. The frame builds the same text: firmware/picpak/main/update_check.c."""
    return f"eink-studio-frame\npicpak\n{version}\n{len(app)}\n{hashlib.sha256(app).hexdigest()}\n".encode()


class Flasher:
    """One frame at a time, in a thread of its own."""

    def __init__(
        self, data_dir: Path, *, firmware: Path = FIRMWARE, run=_esptool, ports=usb_frames, pause=1.0
    ):
        self.root = data_dir / "frame-backups"
        self.firmware, self.run, self.ports, self.pause = firmware, run, ports, pause
        self.job: dict | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # ---------- what the app shows ----------
    def version(self) -> str | None:
        return (_read_json(self.firmware / "manifest.json", None) or {}).get("version")

    def _folder(self, base: str) -> Path:
        return self.root / base.replace(":", "").lower()

    def backup(self, base: str) -> dict | None:
        folder = self._folder(base)
        info = _read_json(folder / "info.json", None)
        return info if isinstance(info, dict) and (folder / "stock.bin").is_file() else None

    def status(self) -> dict:
        backups = []
        for path in sorted(self.root.glob("*/info.json")):
            info = _read_json(path, None)
            if isinstance(info, dict) and info.get("base"):
                backups.append(
                    {
                        "address": bluetooth_address(info["base"]),
                        "made_at": info.get("made_at"),
                        "unfinished": info.get("state") in UNFINISHED,
                    }
                )
        try:
            connected = [bluetooth_address(base) for base in self.ports()]
        except Exception:  # noqa: BLE001 - a system without USB ports is no reason to fail
            _LOGGER.exception("Could not list the USB ports")
            connected = []
        return {"version": self.version(), "connected": connected, "backups": backups, "job": self.job}

    # ---------- starting ----------
    def start(self, address: str, action: str) -> dict:
        base = base_address(address)
        with self._lock:
            if self.job and self.job["state"] == "running":
                raise FlashError("Another frame is being worked on. Wait until it is done.")
            if action == "restore" and self.backup(base) is None:
                raise FlashError("The app has no backup of this frame.")
            if base not in self.ports():
                raise FlashError("The frame is not on USB. Connect it and press its button.")
            self.job = {
                "address": address,
                "action": action,
                "state": "running",
                "step": "check",
                "percent": 0,
            }
            work = self._install if action == "install" else self._restore
            self._thread = threading.Thread(target=self._work, args=(work, base), daemon=True)
            self._thread.start()
        return self.job

    def wait(self) -> None:
        if self._thread:
            self._thread.join()

    def _work(self, work, base: str) -> None:
        try:
            with tempfile.TemporaryDirectory() as folder:
                work(base, Path(folder))
            self._report(state="done", percent=100)
        except FlashError as error:
            self._report(state="failed", message=str(error))
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Working on frame %s failed", base[-5:])
            self._report(state="failed", message="Something went wrong in the app. The log has the details.")

    def _report(self, **change) -> None:
        self.job = {**self.job, **change}

    def _progress(self, step: str, done: int, total: int) -> None:
        self._report(step=step, percent=int(100 * done / total))

    # ---------- talking to the chip ----------
    def _port(self, base: str) -> str | None:
        for _ in range(20):
            port = self.ports().get(base)
            if port:
                return port
            time.sleep(self.pause)
        return None

    def _call(self, base: str, *args: str, connected: bool = True, after: str = "no-reset") -> str:
        """One command, tried again after a lost connection. The port is looked up by address every time."""
        output = ""
        for attempt in range(4):
            port = self._port(base)
            if port is None:
                raise FlashError(
                    "The USB connection was lost. Check the cable, connect the frame and try again."
                )
            common = ["--chip", "esp32c3", "-p", port, "-b", "460800", "--no-stub"]
            if attempt or not connected:  # into the loader, and make sure who answers
                code, output = self.run([*common, "--after", "no-reset", "read-mac"], 60)
                if code == 0 and base.lower() not in output.lower():
                    raise FlashError("Another frame answered on this port. Nothing was written.")
                if code:
                    time.sleep(self.pause * 3)
                    continue
            code, output = self.run([*common, "--before", "no-reset", "--after", after, *args], 180)
            if code == 0:
                return output
            _LOGGER.warning("USB, attempt %d of %s: %s", attempt + 1, args[0], output.strip()[-400:])
            time.sleep(self.pause * 3)
        raise FlashError("The frame stopped answering over USB. Try another cable or port, then try again.")

    def _read(self, base: str, folder: Path, offset: int, size: int) -> bytes:
        path = folder / "read.bin"
        for _ in range(3):
            path.unlink(missing_ok=True)
            self._call(base, "read-flash", hex(offset), hex(size), str(path))
            data = path.read_bytes() if path.is_file() else b""
            if len(data) == size:
                return data
        raise FlashError("The frame could not be read completely. Try again.")

    def _write(self, base: str, folder: Path, parts: dict[int, bytes], flags=SIZE_FLAG) -> None:
        self._call(base, "write-flash", *flags, *self._files(folder, parts))

    def _same(self, base: str, folder: Path, parts: dict[int, bytes], flags=SIZE_FLAG) -> bool:
        """The chip calculates a checksum of what it holds."""
        try:
            self._call(base, "verify-flash", *flags, *self._files(folder, parts))
            return True
        except FlashError:
            return False

    def _files(self, folder: Path, parts: dict[int, bytes]) -> list[str]:
        args = []
        for offset, data in parts.items():
            path = folder / f"part_{offset:06x}.bin"
            path.write_bytes(data)
            args += [hex(offset), str(path)]
        return args

    def _whole(self, base: str, folder: Path, image: bytes, step: str) -> bool:
        for offset in range(0, FLASH_SIZE, CHECK_PART):
            # At 0 without flags: with them the tool would compare a changed first part.
            flags = SIZE_FLAG if offset else ()
            if not self._same(base, folder, {offset: image[offset : offset + CHECK_PART]}, flags):
                return False
            for path in folder.glob("part_*.bin"):
                path.unlink()
            self._progress(step, offset + CHECK_PART, FLASH_SIZE)
        return True

    # ---------- the two jobs ----------
    def _mark(self, base: str, state: str) -> None:
        path = self._folder(base) / "info.json"
        write_json(path, {**(_read_json(path, None) or {}), "state": state})

    def _stored(self, base: str) -> bytes:
        info = self.backup(base) or {}
        image = (self._folder(base) / "stock.bin").read_bytes()
        if len(image) != FLASH_SIZE or hashlib.sha256(image).hexdigest() != info.get("sha256"):
            raise FlashError("The backup of this frame is damaged, so nothing was written.")
        return image

    def _back_up(self, base: str, folder: Path) -> bytes:
        security = self._call(base, "get-security-info")
        if not all(f"{lock}: Disabled" in security for lock in ("Secure Boot", "Flash Encryption")):
            raise FlashError("This frame is locked by its maker, so other firmware cannot run on it.")
        if not STOCK_PARTS <= partitions(self._read(base, folder, TABLE, 0xC00)):
            raise FlashError("This frame does not run the original PicPak firmware. Nothing was changed.")
        target = self._folder(base)
        target.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(target).free < 4 * FLASH_SIZE:
            raise FlashError("There is not enough free space for the backup. It needs 64 MB.")
        image = bytearray()
        for offset in range(0, FLASH_SIZE, READ_PART):
            image += self._read(base, folder, offset, READ_PART)
            self._progress("backup", len(image), FLASH_SIZE)
        image = bytes(image)
        self._report(step="compare", percent=0)
        if not self._whole(base, folder, image, "compare"):
            raise FlashError("The backup does not match the frame, so nothing was changed. Try again.")
        part = target / "stock.part"
        with open(part, "wb") as stream:
            os.chmod(part, 0o600)
            stream.write(image)
            stream.flush()
            os.fsync(stream.fileno())
        part.replace(target / "stock.bin")
        info = {
            "base": base,
            "sha256": hashlib.sha256(image).hexdigest(),
            "serial": serial_in(image),
            "made_at": datetime.now(timezone.utc).isoformat(),
            "state": "stock",
        }
        write_json(target / "info.json", info)
        self._stored(base)  # read back from disk
        return image

    def _install(self, base: str, folder: Path) -> None:
        firmware = bundled_firmware(self.firmware)
        self._call(base, "flash-id", connected=False)
        unfinished = (self.backup(base) or {}).get("state") in UNFINISHED
        image = self._stored(base) if unfinished else self._back_up(base, folder)
        parts = dict(firmware["parts"])
        parts[NVS] = nvs_with_serial(serial_in(image))
        app = parts.pop(APP)
        self._report(step="install", percent=0)
        self._mark(base, "writing")
        for offset in range(0, len(app), WRITE_PART):
            self._write(base, folder, {APP + offset: app[offset : offset + WRITE_PART]})
            self._progress("install", offset, len(app) + WRITE_PART)
        self._write(base, folder, parts, OUR_FLAGS)
        self._report(step="verify", percent=0)
        if not self._same(base, folder, {**parts, APP: app}, OUR_FLAGS):
            raise FlashError(
                "The new firmware did not arrive intact. Leave the frame connected and try again."
            )
        self._mark(base, "installed")
        self._start(base)

    def _restore(self, base: str, folder: Path) -> None:
        image = self._stored(base)
        self._call(base, "flash-id", connected=False)
        self._report(step="restore", percent=0)
        self._mark(base, "restoring")
        offsets = [*range(WRITE_PART, FLASH_SIZE, WRITE_PART), 0]  # the start of the flash goes last
        for index, offset in enumerate(offsets):
            data = {offset: image[offset : offset + WRITE_PART]}
            self._write(base, folder, data, SIZE_FLAG if offset else ())
            (folder / f"part_{offset:06x}.bin").unlink()
            self._progress("restore", index + 1, len(offsets))
        self._report(step="verify", percent=0)
        if not self._whole(base, folder, image, "verify"):
            raise FlashError(
                "The original firmware did not arrive intact. Leave the frame connected and try again."
            )
        self._mark(base, "stock")
        self._start(base)

    def _start(self, base: str) -> None:
        try:
            self._call(base, "read-mac", after="hard-reset")
        except FlashError:
            _LOGGER.warning("The frame is ready but did not restart by itself")


def write_bundle(
    folder: Path, version: str, parts: dict[int, tuple[str, bytes]], signature: str | None = None
) -> None:
    """Used by firmware/picpak/tools/bundle.py: the built firmware as the app expects it."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for offset, (name, data) in sorted(parts.items()):
        (folder / name).write_bytes(data)
        rows.append({"file": name, "offset": offset, "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {"version": version, "parts": rows}
    if signature:
        manifest["signature"] = signature
    text = json.dumps(manifest, indent=2)
    (folder / "manifest.json").write_text(text + "\n", encoding="utf-8")
