"""Firmware over USB, against a pretend chip: the order of the work and what happens when it is interrupted."""

import base64
import hashlib
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from eink_studio import flasher
from eink_studio.flasher import FLASH_SIZE, FlashError, Flasher
from eink_studio.nvs_image import NVS_SIZE, nvs_with_serial
from eink_studio.routes import firmware

BASE, BLUETOOTH = "02:00:00:00:33:9C", "02:00:00:00:33:9E"


def _table(*rows):
    lines = [
        b"\xaa\x50\x01\x02" + at.to_bytes(4, "little") + bytes(4) + name.ljust(16, b"\0") + bytes(4)
        for name, at in rows
    ]
    return b"".join(lines).ljust(0xC00, b"\xff")


def stock_flash():
    flash = bytearray(b"\xff" * FLASH_SIZE)
    flash[0:4] = b"\xe9\x03\x02\x5f"  # says 32 MB, where our own says 16: must stay so
    flash[0x8000:0x8C00] = _table((b"nvs", 0x9000), (b"ota_0", 0x50000), (b"storage", 0x350000))
    text = b'{"serial_number":"D6AB12W"}'
    flash[0x9100 : 0x9100 + len(text)] = text
    flash[0x50000:0x50010] = b"original program"
    flash[0x700000:0x700005] = b"photo"
    return flash


class Chip:
    """What esptool does, on a piece of memory."""

    def __init__(self):
        self.flash = stock_flash()
        self.mac, self.lost, self.locked, self.log = BASE, False, False, []
        self.lose_after = None  # writes until the cable comes loose

    def ports(self):
        return {} if self.lost else {self.mac: "/dev/ttyACM0"}

    def __call__(self, args, timeout):
        assert "--no-stub" in args and "erase-flash" not in args
        names = ("read-mac", "flash-id", "get-security-info", "read-flash", "write-flash", "verify-flash")
        at = next(i for i, value in enumerate(args) if value in names)
        name, rest = args[at], args[at + 1 :]
        flags = [rest.pop(0) for _ in range(len(rest)) if rest and not re.match("0x", rest[0])]
        self.log.append((name, rest[0] if rest else "", tuple(args[: at + 1])))
        if self.lost:
            return 1, "port is gone"
        if name == "read-mac":
            return 0, f"MAC: {self.mac.lower()}"
        if name == "get-security-info":
            return 0, f"Secure Boot: {'Enabled' if self.locked else 'Disabled'}\nFlash Encryption: Disabled"
        if name == "read-flash":
            start, size = int(rest[0], 16), int(rest[1], 16)
            Path(rest[2]).write_bytes(self.flash[start : start + size])
        if name in ("write-flash", "verify-flash"):
            for offset, path in zip(rest[::2], rest[1::2]):
                start, data = int(offset, 16), bytearray(Path(path).read_bytes())
                assert start + len(data) <= FLASH_SIZE
                if start == 0 and "--flash-size" in flags:
                    data[3] = 0x4F  # the real tool changes the header too
                if name == "verify-flash":
                    if self.flash[start : start + len(data)] != data:
                        return 1, "digest mismatch"
                    continue
                if self.lose_after is not None:
                    self.lose_after -= 1
                    if self.lose_after < 0:
                        self.lost = True
                        return 1, "lost"
                end = start + (len(data) + 4095) // 4096 * 4096  # whole sectors are erased
                self.flash[start:end] = bytes(data).ljust(end - start, b"\xff")
        return 0, ""


class FlasherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.chip = Chip()
        self.stock = bytes(self.chip.flash)
        self.flasher = Flasher(self.data, run=self.chip, ports=self.chip.ports, pause=0)

    def do(self, action):
        self.flasher.start(BLUETOOTH, action)
        self.flasher.wait()
        return self.flasher.job

    def test_install_keeps_a_true_backup_and_restore_brings_every_byte_back(self):
        self.assertEqual(self.do("install")["state"], "done", self.flasher.job)
        folder = self.data / "frame-backups/02000000339c"
        self.assertEqual((folder / "stock.bin").read_bytes(), self.stock)
        self.assertEqual((folder / "stock.bin").stat().st_mode & 0o077, 0)
        self.assertEqual(self.flasher.backup(BASE)["serial"], "D6AB12W")
        parts = flasher.bundled_firmware()["parts"]
        self.assertEqual(self.chip.flash[0x20000 : 0x20000 + len(parts[0x20000])], parts[0x20000])
        self.assertEqual(self.chip.flash[0x9000:0xF000], nvs_with_serial("D6AB12W"))
        writes = [at for name, at, _ in self.chip.log if name == "write-flash"]
        self.assertEqual(writes[-1], "0x0")  # what starts the frame goes last
        self.assertIn("hard-reset", self.chip.log[-1][2])
        self.assertEqual(self.do("restore")["state"], "done", self.flasher.job)
        self.assertEqual(self.chip.flash, self.stock)
        self.assertFalse(self.flasher.status()["backups"][0]["unfinished"])

    def test_an_interrupted_install_continues_with_the_first_backup(self):
        self.chip.lose_after = 3
        self.assertEqual(self.do("install")["state"], "failed")
        self.assertIn("USB connection was lost", self.flasher.job["message"])
        self.assertTrue(self.flasher.status()["backups"][0]["unfinished"])
        self.assertNotEqual(self.chip.flash, self.stock)
        self.chip.lost, self.chip.lose_after = False, None
        again = Flasher(self.data, run=self.chip, ports=self.chip.ports, pause=0)  # the app restarted too
        again.start(BLUETOOTH, "install")
        again.wait()
        self.assertEqual(again.job["state"], "done", again.job)
        stored = (self.data / "frame-backups/02000000339c/stock.bin").read_bytes()
        self.assertEqual(stored, self.stock)

    def untouched(self, action, words):
        job = self.do(action)
        self.assertEqual(job["state"], "failed")
        self.assertIn(words, job["message"])
        self.assertNotIn("write-flash", [name for name, *_ in self.chip.log])

    def test_other_firmware_is_left_alone(self):
        self.chip.flash[0x8000:0x8C00] = _table((b"nvs", 0x9000), (b"ota_0", 0x20000))
        self.untouched("install", "does not run the original")

    def test_a_locked_frame_is_left_alone(self):
        self.chip.locked = True
        self.untouched("install", "locked")

    def test_a_copy_the_chip_does_not_confirm_is_not_trusted(self):
        real = self.chip.__call__

        def flaky(args, timeout):
            code, text = real(args, timeout)
            if "read-flash" in args and args[-3] == "0x700000":
                Path(args[-1]).write_bytes(b"\0" * int(args[-2], 16))
            return code, text

        self.flasher.run = flaky
        self.untouched("install", "backup does not match")
        self.assertIsNone(self.flasher.backup(BASE))

    def test_another_frame_on_the_port_is_left_alone(self):
        def other(args, timeout):
            self.chip.log.append((args[-1], "", ()))
            return 0, "MAC: 02:00:00:00:00:01"

        self.flasher.run = other
        self.untouched("install", "Another frame")

    def test_a_damaged_backup_is_never_written(self):
        self.do("install")
        path = self.data / "frame-backups/02000000339c/stock.bin"
        path.write_bytes(b"\0" + path.read_bytes()[1:])
        self.chip.log.clear()
        self.untouched("restore", "damaged")

    def test_no_backup_or_no_cable_does_not_start(self):
        with self.assertRaisesRegex(FlashError, "no backup"):
            self.flasher.start(BLUETOOTH, "restore")
        self.chip.lost = True
        with self.assertRaisesRegex(FlashError, "not on USB"):
            self.flasher.start(BLUETOOTH, "install")

    def test_only_the_chips_own_usb_port_counts(self):
        class Port:
            def __init__(self, vid, pid, serial):
                self.vid, self.pid, self.serial_number, self.device = vid, pid, serial, "/dev/ttyACM1"

        ports = [
            Port(0x303A, 0x831A, "02:00:00:00:00:02"),  # a radio stick of the same chip maker
            Port(0x10C4, 0xEA60, "0001"),
            Port(None, None, None),
            Port(0x303A, 0x1001, BASE.lower()),
        ]
        with patch("serial.tools.list_ports.comports", return_value=ports):
            self.assertEqual(flasher.usb_frames(), {BASE: "/dev/ttyACM1"})

    def test_the_token_does_not_reach_the_tool(self):
        with (
            patch.dict("os.environ", {"SUPERVISOR_TOKEN": "secret"}),
            patch("eink_studio.flasher.subprocess.run") as run,
        ):
            flasher._esptool(["version"], 5)
        self.assertNotIn("SUPERVISOR_TOKEN", run.call_args.kwargs["env"])


class ApiTests(unittest.TestCase):
    def test_status_and_refusals(self):
        with tempfile.TemporaryDirectory() as temp:
            chip = Chip()
            chip.lost = True
            app = FastAPI()
            work = Flasher(Path(temp), run=chip, ports=chip.ports, pause=0)
            app.include_router(firmware.build_router(SimpleNamespace(data_dir=work.root), work))
            client = TestClient(app)
            self.assertEqual(client.get("/api/firmware").json()["connected"], [])
            self.assertEqual(client.post(f"/api/firmware/{BLUETOOTH}/install").status_code, 409)
            self.assertEqual(client.post(f"/api/firmware/{BLUETOOTH}/erase").status_code, 422)
            self.assertEqual(client.post("/api/firmware/nonsense/install").status_code, 422)
            chip.lost = False
            self.assertEqual(client.get("/api/firmware").json()["connected"], [BLUETOOTH])
            self.assertEqual(client.post(f"/api/firmware/{BLUETOOTH}/install").status_code, 202)
            work.wait()
            self.assertEqual(client.get("/api/firmware").json()["job"]["state"], "done")


class BundleTests(unittest.TestCase):
    def test_the_bundled_firmware_is_the_one_in_the_repository(self):
        source = Path(__file__).resolve().parents[2] / "firmware/picpak/main/defaults.h"
        version = re.search(r'define FW_VERSION\s+"([^"]+)"', source.read_text())[1]
        bundle = flasher.bundled_firmware()
        self.assertEqual(bundle["version"], version)
        self.assertEqual(set(bundle["parts"]), {0x0, 0x8000, 0x10000, 0x20000})
        self.assertIn(version.encode(), bundle["parts"][0x20000])
        rows = flasher.partitions(bundle["parts"][0x8000])
        self.assertLessEqual({("nvs", 0x9000), ("otadata", 0x10000), ("ota_0", 0x20000)}, rows)
        # Frames refuse an update that is not signed with the key they know.
        key = re.search(r'define UPDATE_KEY\s+"([^"]+)"', source.read_text())[1]
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(key))
        text = flasher.signed_text(version, bundle["app"])
        public.verify(bytes.fromhex(bundle["update"]["signature"]), text, ec.ECDSA(hashes.SHA256()))
        for private in (b"/Users/", b"/home/", b"/private/"):
            self.assertFalse(any(private in data for data in bundle["parts"].values()))

    def test_settings_area(self):
        """The same bytes as Espressif's own generator makes for this input."""
        image = nvs_with_serial("D6AB12W")
        self.assertEqual(len(image), NVS_SIZE)
        self.assertEqual(hashlib.sha256(image).hexdigest(), GENERATED)
        self.assertEqual(nvs_with_serial(None), b"\xff" * NVS_SIZE)


GENERATED = "83814c9f7b274b2c9556e9b8795d6214f9c72bca72c7a20c3ae1297fad7f7a08"


class OverBluetooth(unittest.TestCase):
    def client(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = FastAPI()
        settings = SimpleNamespace(data_dir=Path(temp.name))
        app.include_router(firmware.build_router(settings, Flasher(Path(temp.name))))
        return TestClient(app)

    def test_the_app_part_goes_to_home_assistant(self):
        job = {"address": BLUETOOTH, "state": "connecting", "percent": 0, "message": None}
        with patch.object(firmware.ha_client, "_ha_api_post", AsyncMock(return_value={"job": job})) as post:
            answer = self.client().post(f"/api/firmware/{BLUETOOTH}/bluetooth")
        self.assertEqual((answer.status_code, answer.json()), (202, {"job": {**job, "name": "picpak-33:9E"}}))
        endpoint, payload = post.call_args.args[1:]
        self.assertEqual((endpoint, payload["address"]), ("eink_studio/frame_install", BLUETOOTH))
        image = base64.b64decode(payload["image"])
        self.assertEqual(image[0], 0xE9)
        self.assertEqual(len(base64.b64decode(payload["screen"])), 30000)  # what the frame shows meanwhile
        self.assertEqual(image[-32:], hashlib.sha256(image[:-32]).digest())
        self.assertLessEqual(len(image), 0x180000)  # a program slot on a frame as sold

    def test_reasons_reach_the_screen(self):
        client = self.client()
        self.assertEqual(client.post("/api/firmware/nothing/bluetooth").status_code, 422)
        with patch.object(firmware.ha_client, "_ha_api_post", AsyncMock(return_value={"error": "Too far"})):
            answer = client.post(f"/api/firmware/{BLUETOOTH}/bluetooth")
        self.assertEqual((answer.status_code, answer.json()["detail"]), (409, "Too far"))
        with patch.object(firmware.ha_client, "_ha_api_get", AsyncMock(side_effect=HTTPException(404))):
            answer = client.get("/api/firmware/bluetooth")
        self.assertIn("Restart Home Assistant", answer.json()["detail"])


if __name__ == "__main__":
    unittest.main()
