"""Real PicPaks with stock firmware: recognising, reading and writing them."""

import asyncio
import base64
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

_DIR = Path(__file__).resolve().parents[1] / "app/eink_studio/integration/custom_components/eink_studio"
_FF00 = "0000ff00-0000-1000-8000-00805f9b34fb"
_ADDRESS = "02:00:00:00:33:9E"


class _HomeAssistantError(Exception):
    pass


def _load_integration():
    """Import protocol.py, stock.py and stock_install.py with stand-ins for bleak and Home Assistant."""
    package = types.ModuleType("frame_pkg")
    package.__path__ = [str(_DIR)]
    bleak = types.ModuleType("bleak")
    bleak.BleakClient, bleak.BleakError = object, type("BleakError", (Exception,), {})
    exceptions = types.ModuleType("homeassistant.exceptions")
    exceptions.HomeAssistantError = _HomeAssistantError
    ble = types.ModuleType("frame_pkg.ble")
    ble.normalize_uuid = lambda short: short
    fakes = {
        "frame_pkg": package,
        "frame_pkg.ble": ble,
        "bleak": bleak,
        "homeassistant": types.ModuleType("homeassistant"),
        "homeassistant.exceptions": exceptions,
    }
    loaded = []
    with patch.dict(sys.modules, fakes):
        for name in ("protocol", "stock", "stock_install"):
            spec = importlib.util.spec_from_file_location(f"frame_pkg.{name}", _DIR / f"{name}.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            setattr(package, name, module)
            spec.loader.exec_module(module)
            loaded.append(module)
    return loaded


proto, stock, stock_install = _load_integration()


class FakeFrame:
    """A stock V1.1 frame as picpak-ble documents it, with real photos in slots 1 and 500."""

    mtu_size = 517
    fail_on = None

    def __init__(self, used=(1, 500), upload_status=0, silent=False, chatty=False):
        self.slots = {slot: b"photo" for slot in used}
        self.shown, self.upload_status, self.silent = 1, upload_status, silent
        self.chatty = chatty  # says something unrelated during an upload
        self.staged, self.notify, self.routes = b"", {}, []
        self.remembered = None  # what a proxy still knows of the firmware it had before
        self.connections, self.cleared = 0, 0

    @property
    def services(self):
        offers = self.remembered or ("FF01", "FF02", "FF03")
        return types.SimpleNamespace(get_characteristic=lambda uuid: uuid if uuid in offers else None)

    async def clear_cache(self):
        self.cleared += 1  # counts from the next connection on, as with a real proxy

    async def __aenter__(self):
        self.connections += 1
        if self.cleared:
            self.remembered = None
        return self

    async def __aexit__(self, *_):
        return False

    async def start_notify(self, channel, callback):
        if not self.services.get_characteristic(channel):
            raise OSError(f"Characteristic {channel} was not found!")
        self.notify[channel] = callback

    def _reply(self, channel, data):
        for start in range(0, len(data), 200):  # split, as over a narrow connection
            self.notify[channel](None, bytearray(data[start : start + 200]))

    async def write_gatt_char(self, channel, packet, response):
        type_, body = packet[1], packet[2:-1]
        self.routes.append((channel, type_))
        if type_ == self.fail_on:
            raise OSError("write failed")
        if self.silent:
            return
        if type_ == 0x08 and channel == "FF02":  # on FF01 a real frame says nothing
            text = lambda value, size: value.encode().ljust(size, b"\0")  # noqa: E731
            info = bytes([83, 2, 0]) + text("v0.0.1", 10) + text("1.1.11", 10) + text("D2AB12W", 30)
            self._reply("FF02", b"\xaa\x08" + info + b"\xff")
            return
        if channel != "FF01":
            return
        slot = int.from_bytes(body[:2], "little")
        if type_ == 0x30:
            self._reply("FF01", b"\xaa\x31" + bytes(int(i in self.slots) for i in range(1, 501)) + b"\xff")
        elif type_ == 0x32:
            self.slots.pop(slot, None)
            self._reply("FF01", b"\xaa\x33" + body[:2] + b"\0\xff")
        elif type_ == 0x01:
            self.staged += body[6:]
            if self.chatty and body[2] == 0:
                self._reply("FF01", b"\xaa\x02" + body[:2] + b"\0\xff")
        elif type_ == 0x04:
            assert body[3:] == hashlib.md5(self.staged).digest()
            if not self.upload_status:
                self.slots[slot] = self.staged
            self._reply("FF01", b"\xaa\x05" + body[:2] + bytes([self.upload_status]) + b"\xff")
        elif type_ == 0x36:
            self.shown = slot
            self._reply("FF01", b"\xaa\x37" + body[:2] + b"\0\xff")


def _exchange(frame, *args):
    info = types.SimpleNamespace(device=None)

    async def no_wait(_seconds):
        return None

    with (
        patch.object(stock, "BleakClient", lambda *_a, **_k: frame),
        patch.object(stock.asyncio, "sleep", no_wait),
    ):
        return asyncio.run(stock.exchange_stock(info, *args))


class Recognising(unittest.TestCase):
    def test_a_real_frame_is_told_apart_by_what_it_calls_itself(self):
        own = {0xFFFF: b"PicPak"}
        self.assertEqual(proto.device_kind(_ADDRESS, [_FF00], own), "frame")  # its name is only its address
        self.assertEqual(proto.device_kind("PicPak", [_FF00], {}), "frame")
        self.assertEqual(proto.device_kind("PICPAK-C6-SIM", [_FF00], {}), "simulator")
        self.assertEqual(proto.stock_name(_ADDRESS), "PicPak 33:9E")

    def test_a_battery_pack_on_the_same_service_is_not_a_frame(self):
        self.assertIsNone(proto.device_kind("36v 10Ah 40A", [_FF00], {}))
        self.assertIsNone(proto.device_kind("PicPak", [], {0xFFFF: b"PicPak"}))


class Exchanging(unittest.TestCase):
    image = bytes(range(250)) * 120

    def test_reading_changes_nothing(self):
        frame = FakeFrame()
        identity = _exchange(frame)
        self.assertEqual(
            (identity["battery_percent"], identity["sw_version"], identity["serial"], identity["kind"]),
            (83, "1.1.11", "D2AB12W", "frame"),
        )
        self.assertEqual(frame.routes, [("FF02", 0x08)])

    def test_a_frame_back_on_its_original_firmware_is_read_again(self):
        frame = FakeFrame()
        frame.remembered = ("setup",)  # of E-Ink Studio firmware
        self.assertEqual(_exchange(frame)["kind"], "frame")
        self.assertEqual((frame.connections, frame.cleared), (2, 1))

    def test_a_frame_that_really_lacks_it_is_tried_only_twice(self):
        frame = FakeFrame()
        frame.remembered = ("setup",)
        frame.clear_cache = AsyncMock()
        with self.assertRaisesRegex(stock.FrameError, "while connecting"), self.assertLogs(stock._LOGGER):
            _exchange(frame)
        self.assertEqual(frame.connections, 2)

    def test_an_image_goes_to_a_free_slot_and_photos_stay(self):
        frame = FakeFrame()
        self.assertEqual(_exchange(frame, self.image)["slot"], 499)
        self.assertEqual(frame.slots, {1: b"photo", 500: b"photo", 499: self.image})
        self.assertEqual(frame.shown, 499)
        self.assertNotIn(("FF01", 0x32), frame.routes)

    def test_the_next_image_replaces_only_our_own(self):
        frame = FakeFrame()
        _exchange(frame, bytes(30000))
        frame.staged = b""
        self.assertEqual(_exchange(frame, self.image, 499)["slot"], 499)
        self.assertEqual(frame.slots, {1: b"photo", 500: b"photo", 499: self.image})

    def test_a_full_frame_keeps_every_photo(self):
        frame = FakeFrame(used=range(1, 501))
        with self.assertRaisesRegex(_HomeAssistantError, "memory is full"):
            _exchange(frame, self.image)
        self.assertEqual(len(frame.slots), 500)

    def test_a_refused_image_is_not_shown(self):
        frame = FakeFrame(upload_status=1)
        with self.assertRaises(stock.FrameError) as caught:
            _exchange(frame, self.image)
        self.assertEqual((caught.exception.slot, frame.shown), (499, 1))

    def test_an_unrelated_message_does_not_stop_the_upload(self):
        frame = FakeFrame(chatty=True)
        self.assertEqual(_exchange(frame, self.image)["slot"], 499)
        self.assertEqual((frame.slots[499], frame.shown), (self.image, 499))

    def test_a_failure_names_the_step(self):
        frame = FakeFrame()
        frame.fail_on = 0x01
        with (
            self.assertLogs(stock._LOGGER, "WARNING"),
            self.assertRaisesRegex(stock.FrameError, "while sending the image"),
        ):
            _exchange(frame, self.image)

    def test_a_narrow_connection_uses_smaller_packets_or_says_so(self):
        self.assertEqual([proto.stock_chunk(m) for m in (517, 212, 150)], [118, 118, 118])
        self.assertLessEqual(len(proto.image_packets(1, bytes(30000), 118)), 255)
        with self.assertRaises(proto.UnsupportedFrame):
            proto.stock_chunk(23)


class InstallFrame(FakeFrame):
    """What V1.1.20 does with a new program: an answer to every packet but the last, then a restart."""

    def __init__(
        self, battery=83, version="1.1.20", largest=237, lose_at=None, damaged=False, mtu=517, **kwargs
    ):
        super().__init__(**kwargs)
        self.lose_on = None
        self.battery, self.version, self.largest, self.lose_at = battery, version, largest, lose_at
        self.damaged, self.mtu_size = damaged, mtu
        self.is_connected, self.running, self.spare, self.size = True, b"original", None, None

    async def write_gatt_char(self, channel, packet, response):
        type_, body = packet[1], packet[2:-1]
        self.routes.append((channel, type_))
        if type_ == 0x08:
            text = lambda value, size: value.encode().ljust(size, b"\0")  # noqa: E731
            info = (
                bytes([self.battery, 2, 0])
                + text("v0.0.1", 10)
                + text(self.version, 10)
                + text("D2AB12W", 30)
            )
            self._reply("FF02", b"\xaa\x08" + info + b"\xff")
            return
        if channel == "FF01":
            if type_ == self.lose_on:
                self.is_connected = False
                raise OSError("gone")
            await super().write_gatt_char(channel, packet, response)
            self.routes.pop()  # noted twice
            return
        assert channel == "FF03"
        if type_ == 0x10:
            assert len(packet) == 33
            self.size, self.spare = int.from_bytes(body[:4], "little"), b""
            return
        index, last, length = int.from_bytes(body[:2], "little"), body[2], body[3]
        assert len(body) == 4 + length and length <= 237
        if index == self.lose_at:
            self.is_connected = False
            raise OSError("gone")
        if length > self.largest:
            self._reply("FF03", b"\xaa\x12" + body[:2] + b"\xff\xff")
            return
        self.spare += body[4:]
        if last and self.damaged:
            self._reply("FF03", b"\xaa\x12" + body[:2] + b"\xff\xff")
        elif last:
            assert len(self.spare) == self.size
            self.running, self.is_connected = self.spare, False
            raise OSError("restarted")
        else:
            self._reply("FF03", b"\xaa\x12" + body[:2] + b"\x00\xff")


class InstallingOverBluetooth(unittest.TestCase):
    image = b"\xe9" + bytes(range(256)) * 100

    notice = bytes(range(250)) * 120

    def install(self, frame, image=None, screen=None):
        self.said = []

        async def no_wait(_seconds):
            return None

        with (
            patch.object(stock, "BleakClient", lambda *_a, **_k: frame),
            patch.object(stock_install.asyncio, "sleep", no_wait),
        ):
            asyncio.run(
                stock_install.send_firmware(
                    types.SimpleNamespace(device=None),
                    image or self.image,
                    "0.1.2",
                    lambda **now: self.said.append(now),
                    screen,
                )
            )

    def refused(self, frame, reason, logged=True, image=None):
        with self.assertRaisesRegex(stock.FrameError, reason):
            if logged:
                with self.assertLogs(stock_install._LOGGER, "WARNING"):
                    self.install(frame, image)
            else:
                self.install(frame, image)
        self.assertEqual(frame.running, b"original")

    def test_the_whole_program_arrives_and_photos_stay(self):
        frame = InstallFrame()
        self.install(frame)
        self.assertEqual(frame.running, self.image)
        self.assertEqual(frame.slots, {1: b"photo", 500: b"photo"})
        self.assertEqual({route for route in frame.routes}, {("FF02", 0x08), ("FF03", 0x10), ("FF03", 0x11)})
        self.assertEqual(self.said[-1]["state"], "checking")

    def test_it_can_be_installed_again_after_going_back(self):
        frame = InstallFrame()
        frame.remembered = ("FF01", "FF02")
        self.install(frame)
        self.assertEqual(frame.running, self.image)
        self.assertEqual((frame.connections, frame.cleared), (2, 1))

    def test_smaller_packets_when_the_frame_or_the_connection_wants_them(self):
        frame = InstallFrame(largest=118)
        with self.assertLogs(stock_install._LOGGER, "WARNING"):
            self.install(frame)
        self.assertEqual(frame.running, self.image)
        frame = InstallFrame(largest=118, mtu=185)
        self.install(frame)
        self.assertEqual(frame.running, self.image)

    def test_the_frame_says_that_it_is_being_installed(self):
        frame = InstallFrame()
        self.install(frame, screen=self.notice)
        self.assertEqual((frame.staged, frame.shown), (self.notice, 499))
        self.assertEqual(frame.running, self.image)
        self.assertEqual(frame.slots, {1: b"photo", 500: b"photo"})  # and nothing of ours stays behind
        self.assertLess(frame.routes.index(("FF01", 0x36)), frame.routes.index(("FF03", 0x10)))
        self.assertEqual([self.said[0]["state"], self.said[-1]["state"]], ["preparing", "checking"])

    def test_a_frame_that_cannot_show_it_is_installed_all_the_same(self):
        for frame in (InstallFrame(used=range(1, 501)), InstallFrame(upload_status=1)):
            photos = dict(frame.slots)
            with self.assertLogs(stock_install._LOGGER, "WARNING"):
                self.install(frame, screen=self.notice)
            self.assertEqual((frame.running, frame.slots), (self.image, photos))

    def test_a_connection_lost_around_the_picture_is_not_a_success(self):
        for command in (0x36, 0x32):  # showing it, removing it
            frame = InstallFrame()
            frame.lose_on = command
            with (
                self.assertLogs(stock_install._LOGGER, "WARNING"),
                self.assertRaisesRegex(stock.FrameError, "Lost contact"),
            ):
                self.install(frame, screen=self.notice)
            self.assertEqual(frame.running, b"original")

    def test_a_refused_program_leaves_no_picture_in_memory(self):
        frame = InstallFrame(damaged=True)
        with self.assertLogs(stock_install._LOGGER, "WARNING"), self.assertRaises(stock.FrameError):
            self.install(frame, screen=self.notice)
        self.assertEqual(frame.slots, {1: b"photo", 500: b"photo"})
        self.assertEqual(frame.routes.count(("FF01", 0x32)), 1)  # not again at the second attempt

    def test_a_lost_connection_leaves_the_original_program(self):
        self.refused(InstallFrame(lose_at=30), "Lost contact.*still has its original program")

    def test_a_damaged_program_is_never_started(self):
        self.refused(InstallFrame(damaged=True), "did not accept.*still has its original program")

    def test_nothing_is_sent_to_a_frame_that_should_not_have_it(self):
        for frame, reason in (
            (InstallFrame(battery=39), "It has 39% battery and needs at least 40%"),
            (InstallFrame(version="2.0.0"), "not known to work"),
            (InstallFrame(mtu=23), "too narrow"),
        ):
            self.refused(frame, reason, logged=False)
            self.assertEqual(frame.routes, [("FF02", 0x08)])
        frame = InstallFrame()
        self.refused(frame, "does not fit", logged=False, image=b"\xe9" * (0x180000 + 1))
        self.assertEqual(frame.routes, [])


class _Request(dict):
    """A request that can also have a body."""


class InstallView(unittest.TestCase):
    """The part in Home Assistant that starts an installation and says how far it is."""

    def setUp(self):
        http = types.ModuleType("homeassistant.components.http")
        http.HomeAssistantView = type(
            "View", (), {"json": lambda self, data, status=200: (status, json.loads(json.dumps(data)))}
        )
        exceptions = types.ModuleType("homeassistant.exceptions")
        exceptions.HomeAssistantError = _HomeAssistantError
        near = types.ModuleType("frame_pkg.nearby")
        near.nearby, near.kind_of = lambda _hass: self.near, lambda info: info.kind
        package = types.ModuleType("frame_pkg")
        package.__path__ = [str(_DIR)]
        fakes = {
            "frame_pkg": package,
            "frame_pkg.nearby": near,
            "frame_pkg.stock": stock,
            "frame_pkg.stock_install": stock_install,
            "homeassistant": types.ModuleType("homeassistant"),
            "homeassistant.components": types.ModuleType("homeassistant.components"),
            "homeassistant.components.http": http,
            "homeassistant.exceptions": exceptions,
        }
        with patch.dict(sys.modules, fakes):
            spec = importlib.util.spec_from_file_location(
                "frame_pkg.frame_install", _DIR / "frame_install.py"
            )
            self.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)
        self.near = {_ADDRESS: types.SimpleNamespace(kind="frame")}
        self.good = {"address": _ADDRESS, "version": "0.1.2", "image": base64.b64encode(b"\xe9abc").decode()}

    def run_install(self, send, payload=None, admin=True):
        async def scenario():
            tasks = []
            hass = types.SimpleNamespace(
                async_create_background_task=lambda work, _name: tasks.append(asyncio.ensure_future(work))
            )
            view = self.module.FrameInstallView(hass)

            class Request(dict):
                async def json(_self):
                    return self.good if payload is None else payload

            request = Request(hass_user=types.SimpleNamespace(is_admin=admin))
            first = await view.post(request)
            second = await view.post(request)
            await asyncio.gather(*tasks)
            return first, second, await view.get(request)

        with patch.object(self.module, "send_firmware", send):
            return asyncio.run(scenario())

    def test_it_is_ready_when_the_frame_comes_back_with_our_firmware(self):
        async def send(info, image, version, report, screen):
            self.assertEqual((image, version, screen), (b"\xe9abc", "0.1.2", bytes(30000)))
            report(state="sending", percent=50)
            self.near = {_ADDRESS: types.SimpleNamespace(kind="studio")}

        payload = {**self.good, "screen": base64.b64encode(bytes(30000)).decode()}
        first, second, last = self.run_install(send, payload)
        self.assertEqual(first[1]["job"]["state"], "connecting")
        self.assertIn("already being installed", second[1]["error"])
        self.assertEqual(last[1]["job"]["state"], "done")

    def run_several(self, send, count, during):
        """Start `count` frames at once; `during(view, get)` looks on while they are busy."""
        addresses = [f"02:00:00:00:00:{n:02X}" for n in range(1, count + 1)]
        self.near = {a: types.SimpleNamespace(kind="frame", address=a) for a in addresses}

        async def scenario():
            tasks = []
            hass = types.SimpleNamespace(
                async_create_background_task=lambda work, _name: tasks.append(asyncio.ensure_future(work))
            )
            view = self.module.FrameInstallView(hass)

            def request(payload=None):
                async def body():
                    return payload

                made = _Request(hass_user=types.SimpleNamespace(is_admin=True))
                made.json = body
                return made

            async def states():
                jobs = (await view.get(request()))[1]["jobs"]
                return [job["state"] for job in jobs]

            for address in addresses:
                await view.post(request({**self.good, "address": address}))
                await asyncio.sleep(0)
            await during(addresses, states)
            await asyncio.gather(*tasks)
            return await states()

        real_sleep = asyncio.sleep
        with (
            patch.object(self.module, "send_firmware", send),
            patch.object(self.module.asyncio, "sleep", lambda _seconds: real_sleep(0)),
        ):
            return asyncio.run(scenario())

    def test_two_at_a_time_and_the_rest_waits(self):
        busy, most, gates = set(), [], {}

        async def send(info, *_args):
            busy.add(info.address)
            most.append(len(busy))
            gates[info.address] = asyncio.Event()
            await gates[info.address].wait()
            busy.discard(info.address)
            self.near[info.address] = types.SimpleNamespace(kind="studio")

        async def during(addresses, states):
            self.assertEqual(await states(), ["connecting", "connecting", "waiting"])
            # The third stops listening before it is its turn.
            waiting = self.near.pop(addresses[2])
            gates[addresses[0]].set()
            for _ in range(20):
                await asyncio.sleep(0)
            self.assertEqual(await states(), ["done", "connecting", "button"])
            self.near[addresses[2]] = waiting
            while addresses[2] not in gates:
                await asyncio.sleep(0)
            for gate in gates.values():
                gate.set()

        self.assertEqual(self.run_several(send, 3, during), ["done", "done", "done"])
        self.assertEqual(max(most), 2)

    def test_one_failure_leaves_the_others_alone(self):
        async def send(info, *_args):
            if info.address.endswith("01"):
                raise stock.FrameError("Charge the frame first.")
            self.near[info.address] = types.SimpleNamespace(kind="studio")

        async def during(_addresses, _states):
            pass

        self.assertEqual(self.run_several(send, 3, during), ["failed", "done", "done"])

    def test_a_failure_says_why(self):
        async def send(*_args):
            raise stock.FrameError("Charge the frame first.")

        last = self.run_install(send)[2]
        self.assertEqual(
            (last[1]["job"]["state"], last[1]["job"]["message"]), ("failed", "Charge the frame first.")
        )

    def test_who_and_what_is_refused(self):
        send = AsyncMock()
        self.assertEqual(self.run_install(send, admin=False)[0][0], 403)
        for wrong in (
            {},
            [],
            {**self.good, "image": "?"},
            {**self.good, "screen": "AAAA"},
            {**self.good, "address": "x"},
        ):
            self.assertEqual(self.run_install(send, wrong)[0][0], 400)
        self.near = {}
        self.assertIn("not in reach", self.run_install(send)[0][1]["error"])
        send.assert_not_called()


class AddingAndSending(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = Settings(
            data_dir=Path(self.temp.name),
            log_level="info",
            install_integration=False,
            ha_config_dir=None,
            supervisor_token=None,
        )
        self.client = TestClient(create_app(replace(settings, supervisor_token="test")))
        self.calls, self.reply = [], {}
        patcher = patch("eink_studio.ha_client._ha_api_post", new_callable=AsyncMock)
        patcher.start().side_effect = self._answer
        self.addCleanup(patcher.stop)

    def _answer(self, _settings, service, payload, **_kwargs):
        if service.endswith("nearby"):
            return {
                "service_response": {"screens": [{"address": _ADDRESS, "name": "PicPak 33:9E", "rssi": -67}]}
            }
        self.calls.append(payload)
        identity = {"kind": "frame", "hw_version": "v0.0.1", "sw_version": "1.1.11", "serial": "D2AB12W"}
        return {"service_response": self.reply or {**identity, "battery_percent": 83 - len(self.calls)}}

    def _add(self):
        item = self.client.get("/api/designs").json()[0]
        body = {"name": "Hall", "kind": "c6", "discovery_token": _ADDRESS}
        body["assignment"] = {"type": "item", "item_id": item["id"]}
        result = self.client.post("/api/devices", json=body)
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()["id"]

    def _device(self, device_id):
        return next(d for d in self.client.get("/api/devices").json() if d["id"] == device_id)

    def test_add_reads_once_then_send_uses_and_remembers_our_slot(self):
        names = lambda: [r["name"] for r in self.client.get("/api/devices/discovered").json()]  # noqa: E731
        self.assertEqual(names(), ["picpak-33:9E"])
        found = self.client.post(f"/api/devices/discovered/{_ADDRESS}/identify").json()
        self.assertEqual(names(), ["picpak-white-33:9E"])  # the colour is remembered
        self.assertEqual((found["case_color"], found["suggested_name"]), ("white", "picpak-white-33:9E"))
        device_id = self._add()
        self.assertEqual(len(self.calls), 1)  # the dialog's read is reused
        self.assertEqual(names(), ["picpak-white-33:9E"])  # not the default colour of a screen
        device = self._device(device_id)
        self.assertEqual((device["firmware"]["mode"], device["battery_percent"]), ("stock", 82))
        self.assertTrue(device["needs_send"])

        self.reply = {"kind": "frame", "battery_percent": 80, "slot": 499}
        self.assertEqual(self.client.post(f"/api/devices/{device_id}/send-frame").status_code, 200)
        self.assertNotIn("slot", self.calls[-1])
        device = self._device(device_id)
        self.assertEqual((device["needs_send"], device["battery_percent"]), (False, 80))
        self.client.post(f"/api/devices/{device_id}/send-frame")
        self.assertEqual(self.calls[-1]["slot"], 499)

    def test_a_failed_send_gives_the_reason_and_still_waits(self):
        device_id = self._add()
        self.reply = {"error": "The frame is not in reach.", "slot": 498}
        result = self.client.post(f"/api/devices/{device_id}/send-frame")
        self.assertEqual((result.status_code, result.json()["detail"]), (502, "The frame is not in reach."))
        self.assertTrue(self._device(device_id)["needs_send"])
        self.client.post(f"/api/devices/{device_id}/send-frame")
        self.assertEqual(self.calls[-1]["slot"], 498)


if __name__ == "__main__":
    unittest.main()
