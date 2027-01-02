"""Run the app's side of the setup against the frame's own C code: check_host.py HOST_FRAME [ROUNDS]"""

import hashlib
import importlib.util
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "eink_studio/app/eink_studio/integration/custom_components/eink_studio/secure_setup.py"
spec = importlib.util.spec_from_file_location("secure_setup", CLIENT)
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class Host:
    def __init__(self, path):
        self.run = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(self, line):
        self.run.stdin.write(line + "\n")
        self.run.stdin.flush()
        return self.run.stdout.readline().strip()

    def send(self, kind, data):
        reply = self.ask(f"{kind} {data.hex()}")
        return None if reply == "refused" else bytes.fromhex(reply)


def connect(host, code):
    host.ask("open")
    session = s.SecureSession(code)
    answer = host.send("session", session.hello())
    if answer is None:
        return None
    answer = host.send("session", session.prove(answer))
    if answer is None:
        return None
    session.finish(answer)
    return session


def rigged(host, key):
    """Log in without the code, with a public key that makes the shared secret zero."""
    host.ask("open")
    answer = host.send("session", s.message(0, [(1, s.USERNAME), (2, key)]))
    if answer is None:
        return False
    fields = s.read_message(answer, 1)
    secret = s.digest(b"")
    proof = s.digest(s.GROUP, s.digest(s.USERNAME), fields[3], key, fields[2], secret)
    return host.send("session", s.message(2, [(1, proof)])) is not None


def check_updates(host):
    for version, than, newer in (
        ("0.1.10", "0.1.9", 1), ("0.2.0", "0.1.9", 1), ("0.1.5", "0.1.5", 0), ("0.1.4", "0.1.5", 0),
        ("0.1.6x", "0.1.5", 0), ("1.0", "0.1.5", 0), ("0.99999.0", "0.1.5", 0), ("-1.0.0", "0.1.5", 0),
    ):  # fmt: skip
        assert host.ask(f"newer {version} {than}") == str(newer), (version, than)

    from cryptography.hazmat.primitives.asymmetric import ec

    sys.path[:0] = [str(ROOT / "firmware/picpak/tools"), str(ROOT / "eink_studio/app")]
    import signing
    from eink_studio.flasher import bundled_firmware, signed_text

    key, other, app = (
        ec.generate_private_key(ec.SECP256R1()),
        ec.generate_private_key(ec.SECP256R1()),
        b"program" * 99,
    )

    def signed(signature, version="0.2.0", data=app, trust=key):
        sum_ = hashlib.sha256(data).hexdigest()
        return host.ask(f"signed {signing.public_hex(trust)} {version} {len(data)} {sum_} {signature}") == "1"

    for _ in range(20):
        good = signing.sign(signed_text("0.2.0", app), key)
        assert signed(good)
        assert (
            not signed(good, version="0.2.1")
            and not signed(good, data=app + b"!")
            and not signed(good, trust=other)
        )
        assert (
            not signed(good[:-2] + f"{int(good[-2:], 16) ^ 1:02x}")
            and not signed(good[:-2])
            and not signed(good + "00")
        )
    assert not signed("3006020100020100") and not signed("00" * 72)
    print("only firmware with the right signature, version, size and content is accepted")

    # What comes with the app must be what frames with the key in the source accept.
    trusted = re.search(r'UPDATE_KEY\s+"(\w+)"', (ROOT / "firmware/picpak/main/defaults.h").read_text())[1]
    update = bundled_firmware()["update"]
    line = f"signed {trusted} {update['version']} {update['size']} {update['sha256']} {update['signature']}"
    assert host.ask(line) == "1", "frames would refuse the firmware in the app"
    print(f"frames accept the firmware in the app, {update['version']}")


def check_visits(host):
    """The app's own side of a visit over Bluetooth against the frame's."""
    import asyncio
    import json
    import tempfile
    from types import SimpleNamespace

    sys.path.insert(0, str(ROOT / "eink_studio/app"))
    from eink_studio import bluetooth_visits, wifi_frames

    mac = "02:00:00:00:33:9E"
    with tempfile.TemporaryDirectory() as folder:
        settings = SimpleNamespace(data_dir=Path(folder))
        wifi_frames.link(settings, "wall", mac, "picpak-00339e")
        _, token = wifi_frames.hand_out_key(settings, mac)
        image, seen = b"", []

        async def visit(device, report):
            seen.append((device, report))
            return {"next_poll_s": 1800}, image, {}

        visits = bluetooth_visits.Visits(settings, visit, lambda *_: None)
        report = {"fw_version": "0.1.6", "battery_pct": 61, "etag": '"' + "0" * 32 + '"'}
        for round_ in range(200):
            image = bytes([1]) + bytes(29998) + bytes([2]) if round_ % 2 else b""
            theirs = hashlib.sha256(bytes([round_])).digest()[:16]
            plain = mac.replace(":", "")
            first = visits.begin(bluetooth_visits.HELLO + bytes.fromhex(plain) + theirs)
            nonces = (theirs + first["data"]).hex()
            sealed = host.ask(f"visit {token} {plain} {nonces} {json.dumps(report).encode().hex()}")
            back = asyncio.run(visits.report(first["visit"], bytes.fromhex(sealed), None))
            assert seen[-1] == ("wall", report | {"rssi": None})
            data = bytearray(back["data"])
            visits.done(back["visit"])
            if round_ % 10 == 9:
                data[round_ * 7] ^= 1
            (Path(folder) / "answer").write_bytes(data)
            got = host.ask(str(Path(folder) / "answer"))
            wanted = '1 2 {"next_poll_s":1800}' if image else '-1 -1 {"next_poll_s":1800}'
            assert got == ("refused" if round_ % 10 == 9 else wanted), (round_, got)
    print("the app and the frame understand each other over Bluetooth; a changed answer is refused")

    from eink_studio import frame_network

    network = {"ssid": "Thuis 5G é", "password": 'a "secret" \\ word'}
    for round_ in range(60):
        public = bytes.fromhex(host.ask(f"box {token}"))
        secret = hashlib.sha256(token.encode()).digest()
        box = bytearray(frame_network.seal(secret, public, network))
        if round_ % 3 == 1:
            box[round_] ^= 4
        if round_ % 3 == 2:
            box = frame_network.seal(hashlib.sha256(b"of another frame").digest(), public, network)
        got = host.ask(bytes(box).hex())
        assert got == "refused" if round_ % 3 else json.loads(got) == network, (round_, got)
    for low in (0, 1):  # public keys that make the outcome known to anybody
        host.ask(f"box {token}")
        assert host.ask((bytes([low]) + bytes(31) + bytes(40)).hex()) == "refused"
    print("a new network reaches the frame sealed; a changed box or one for another frame is refused")

    wifi, bluetooth = "1", "2"
    for (only, needs, wifi_misses, bluetooth_misses, wake), way in {
        (0, 0, 0, 0, 5): wifi + bluetooth,
        (0, 0, 2, 0, 5): wifi + bluetooth,
        (0, 0, 3, 0, 5): bluetooth + wifi,
        (0, 0, 3, 3, 16): wifi + bluetooth,
        (1, 0, 0, 0, 5): bluetooth + "0",
        (1, 0, 0, 3, 5): bluetooth + wifi,
        (1, 1, 3, 0, 5): wifi + "0",
        (0, 1, 3, 0, 5): wifi + "0",
    }.items():
        assert host.ask(f"plan {only} {needs} {wifi_misses} {bluetooth_misses} {wake}") == way, way
    print("a frame can always find its way back")


def check_screens(host):
    """The frame fills in its screens as the app draws them, and reports them by the names the app knows."""
    import tempfile

    sys.path.insert(0, str(ROOT / "eink_studio/app"))
    from eink_studio.render.frame_screens import SCREENS, WITH_VALUES, own_screen

    header = (ROOT / "firmware/picpak/main/config_store.h").read_text()
    listed = re.search(r"typedef enum \{(.*?)\} splash_t;", header, re.S)[1]
    names = [host.ask(f"splash {n}") for n in range(1, len(re.findall(r"SPLASH_\w+", listed)) - 1)]
    assert sorted(names) == sorted(SCREENS), names
    assert host.ask("splash 0") == host.ask("splash 255") == "unknown"

    base = ROOT / "firmware/picpak/main/assets"
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "screen"
        for name in SCREENS:
            for value in ("45%", "1 h 5 min") if name in WITH_VALUES else ("",):
                if value:
                    line = f"filled {base}/screen_{name}.bin 33:9E {value.replace(' ', '_')} 0.1.13 {out}"
                else:
                    line = f"screen {base}/screen_{name}.bin - 33:9E {out}"
                assert host.ask(line) == "ok"
                assert out.read_bytes() == own_screen(name, "PicPak 33:9E", value, "0.1.13").frame, name
    print("the app draws the frame's own screens as the frame does")


def check_presses(host):
    up, down = "." * 10, "#" * 10
    for name, button, twice in (
        ("one press", up * 9, False),
        ("two presses", up + down + up, True),
        ("first press still down", down + up + down + up, True),
        ("one press, let go late", down * 3 + up * 6, False),
        ("a bouncing contact", "#.#..#.##." + up * 8, False),
        ("a second press that bounces", up + "#.#.##." + down, True),
    ):
        assert (int(host.ask(f"again {button}")) >= 0) == twice, name
    nothing, once, twice = "0", "1", "2"
    for name, button, seen in (
        ("one tap", down + up * 5, once),
        ("over before the watch began", up * 5, once),
        ("two quick taps", down + up + down + up * 5, twice),
        ("two very quick taps", "#" * 5 + "." * 5 + "#" * 5 + up * 5, twice),
        ("the second just before the end", down + "." * 24 + "#" * 8 + up * 5, twice),
        ("held", down * 10, nothing),
        ("a tap that bounces", down + ".#..#." + up * 5, once),
    ):
        assert host.ask(f"early {button}") == seen, name
    moved = "3"
    for name, button, seen in (
        ("nobody pressed", up * 5, moved),
        ("a tap that also moved the frame", down + up * 5, once),
        ("the tap comes a little later", up + down + up * 5, once),
        ("two quick taps", up + down + up + down + up * 5, twice),
        ("held", up + down * 10, nothing),
    ):
        assert host.ask(f"moved {button}") == seen, name
    assert host.ask("moved " + ".." + "#" * 100) == nothing, "a held button must reach the frame itself"
    # Moving the frame without a computer: the seconds asleep and awake, and how long it then stops feeling.
    for name, looks, pauses in (
        ("carrying it around for three minutes", ",".join(["2:5"] * 23), [0] * 23),
        (
            "a bag",
            "1:45,1:45,1:45,1:45,60:45,120:45,240:45,480:45,960:45,1800:45,1800:45",
            [0, 0, 60, "-", 120, 240, 480, 960, 1800, 1800, 1800],
        ),
        (
            "lying still gives everything back",
            "1:45,1:45,1:45,360:5,300:45,1:45,1:45",
            [0, 0, 60, 0, 0, 0, 60],
        ),
        ("a pause is not lying still", "1:45,1:45,1:45,60:45,299:45", [0, 0, 60, 120, 240]),
    ):
        answer = host.ask(f"moves {looks}").split()
        assert answer == [str(pause) for pause in pauses], (name, answer)
    # What two real frames measured on 27 December 2026, and what should be told: S started, D done, G gone.
    wall = "30:3886,30:3886,5:3883,5:3883,5:3884,5:3880,5:3883"
    climb = "5:4064,3:4119,5:4133,5:4141,5:4144,5:4148,5:4158,5:4158,5:4173,5:4176,5:4178"
    full = "5:4144,5:4131,1:4128"
    for name, seen, told in (
        ("from 62% to full", f"{wall},{climb},{full}", ".......S..........D53.."),
        ("unplugged when full", f"{wall},{climb},{full},9:4129m,30:4128", ".......S..........D53..G."),
        ("unplugged half-way", f"{wall},5:4064,3:4119,5:4133,2:4040m,30:3990,30:3985", ".......S..G.."),
        ("half-way, but not felt", f"{wall},5:4064,3:4119,5:4133,5:4010,30:3990", ".......S..G."),
        ("moved while charging", f"{wall},5:4064,3:4119m,5:4133m,5:4141", ".......S..."),
        ("a full one", "5:4128,5:4129,3:4160m,5:4131,30:4129,9:4129m", "..SD5.G"),
        ("lying on a shelf", "30:4129,5:4129,5:4126,1:4119r,30:4129,5:4133,30:4090", "......."),
        ("a visit right after a refresh", "30:3700,1:3685r,1:3684r,30:3700", "...."),
        ("a computer", "30:3883,1:4060mc,30:4100c,1:4060m,30:4040", "....."),
        ("from the charger to a computer", "30:3883,1:4060m,5:4070mc,30:4100c", ".SG."),
        ("in again after full", "30:3883,1:4064m,50:4170,5:4140,30:4129,600:4125m,1:4158", ".S.D55.GS"),
    ):
        answer = host.ask(f"charge {seen}")
        assert answer == told, (name, answer, told)
    assert [host.ask(f"minutes {n}") for n in (0, 55, 60, 125)] == ["", "55 min", "1 h 0 min", "2 h 5 min"]
    # Full without the cable, almost full, half-way the straight part, the old points, empty.
    levels = [int(host.ask(f"battery {mv}")) for mv in (4200, 4130, 4128, 4040, 3950, 3900, 3600, 3400, 3000)]
    assert levels == [100, 100, 100, 88, 75, 65, 8, 0, 0], levels
    assert [int(host.ask(f"battery {mv}")) for mv in range(3400, 4131)] == sorted(
        int(host.ask(f"battery {mv}")) for mv in range(3400, 4131)
    )
    print("a second press is told from a bouncing contact, also before the frame has started")


def check_knocks(host):
    """What the frame takes for a knock. These movements are made up; real ones have to confirm them."""
    import json
    import tempfile
    from math import cos, exp, pi, sin

    rate, g = 833, 1000 / 0.244

    def seconds(length, force):
        """Measurements of a force in g, on top of a frame that hangs upright, behind the sensor's own 400 Hz filter."""
        finer, smooth, seen = 16, 0.0, []
        for i in range(int(length * rate) * finer):
            smooth += (force(i / rate / finer) - smooth) * (1 - exp(-2 * pi * 400 / rate / finer))
            if i % finer == 0:
                seen.append((smooth, 1 + 0.3 * smooth, 0.02 * sin(i)))
        return seen

    def bump(at, strength, lasts=0.004):
        """It hits something and stops; what is loose in it rings on for a moment."""

        def force(t):
            if t < at:
                return 0
            ringing = 0.2 * strength * exp(-(t - at) / 0.02) * sin(2 * pi * 150 * (t - at))
            return ringing + (strength * sin(pi * (t - at) / lasts) if t < at + lasts else 0)

        return force

    def together(*forces):
        return lambda t: sum(force(t) for force in forces)

    def picked_up(t):
        return 0.8 * sin(2 * pi * 1.5 * t) * (1 - cos(2 * pi * t / 2)) / 2 + 0.05 * sin(2 * pi * 9 * t)

    def feel(measured):
        with tempfile.NamedTemporaryFile() as file:
            rows = (max(-32768, min(32767, round(v * g))) for row in measured for v in row)
            file.write(b"".join(v.to_bytes(2, "little", signed=True) for v in rows))
            file.flush()
            *knocks, moved, jolt = host.ask(f"feel {file.name}").split()
        moved, looks = map(int, moved.split("/"))
        return [tuple(map(int, knock.split(":"))) for knock in knocks], moved / looks, int(jolt)

    for name, force, moves in (
        ("lying still", lambda t: 0, False),
        ("picked up and turned", picked_up, True),
        ("held as still as a hand can", lambda t: 0.04 * sin(2 * pi * 9 * t), True),
        ("shaken hard, five times a second", lambda t: 2.5 * sin(2 * pi * 5 * t), True),
        ("shaken hard for a second", lambda t: 2.5 * sin(2 * pi * 5 * t) * (t < 1), None),
        ("a door slams, and the wall trembles", lambda t: 0.3 * exp(-t / 0.15) * sin(2 * pi * 40 * t), None),
        ("carried down the stairs", lambda t: 0.9 * max(0, sin(2 * pi * 2 * t)) ** 4, True),
    ):
        knocks, moved, jolt = feel(seconds(4, force))
        assert not knocks and jolt < 750 * 0.8, (name, knocks, jolt)
        assert moves is None or (moved > 0.2) == moves, (name, moved)
    for name, force, at in (
        ("two frames tapped gently", together(picked_up, bump(1.5, 2, 0.006)), 1.5),
        ("two frames tapped", bump(1.5, 4), 1.5),
        ("tapped twice", together(bump(1, 4), bump(1.35, 3)), 1.35),
        ("put on a table, which is a knock too", bump(2, 5), 2),
    ):
        knocks, _, _ = feel(seconds(4, force))
        assert len(knocks) == 1 and 0 <= knocks[0][0] - at * 1000 < 60 and knocks[0][1] >= 750, (name, knocks)
    # One of the two was still starting at the first tap. Both tell of the last one, so at the same moment.
    # And where in a look of 50 ms it came makes no difference.
    taps = together(bump(0.6, 4), bump(1.0, 3))
    early = feel(seconds(3, taps))[0]
    for later in (0.8, 0.81, 0.82, 0.83, 0.84):
        late = feel(seconds(3, lambda t, later=later: taps(t + later)))[0]
        assert abs(early[0][0] - (late[0][0] + later * 1000)) < 5, (later, early, late)
    rattles = together(*(bump(0.3 * n, 3) for n in range(1, 16)))
    assert feel(seconds(7, rattles))[0] == [], "a bag that goes on and on"
    assert feel(seconds(0.5, lambda t: 0))[2] < 100, "the sensor starting is no jolt"
    turned = [(0, 1, 0)] * 833 + [(-9, -9, -9)] * 41 + [(0, -1, 0)] * 833  # the 21st look was lost
    assert feel(turned)[::2] == ([], 0), "between two looks with one missing it can have turned slowly"

    hour = 3600
    for name, asks, answers in (
        ("three in vain, then it stays quiet", "9v,60v,60v,60v,600v", "11100"),
        ("one comes back after eight hours", f"9v,60v,60v,60v,{8 * hour}v,60v", "111010"),
        ("counted from the first one", f"9v,{7 * hour}v,60v,60v,{hour}v", "11101"),
        ("all of them after a day", f"9v,60v,60v,{24 * hour}v,60v,60v,60v", "1111110"),
        ("a press, or someone who waits for it", "9v,60v,60v,60v,60a,60v,60v,60v,60v", "111011110"),
    ):
        assert host.ask(f"asks {asks}") == answers, (name, host.ask(f"asks {asks}"))
    report = '{"battery_pct":61,"net":"a"}'
    told = json.loads(host.ask(f"adds 461 12345 15990 {report}"))
    assert told == {"battery_pct": 61, "net": "a", "knock_ms": 12345, "knock_mg": 15990}
    assert host.ask(f"adds {len(report) + 40} 1 1 {report}") == report, "no room, so the report stays whole"
    assert host.ask("motion") == "0", "measurements get lost or mixed up"
    print("a knock is told from moving and from a slamming door, and asks the app three times in vain at most")


def check_photos(path):
    """A photo as the app makes it, drawn by the frame's own code on a panel that checks what it gets."""
    import tempfile

    import numpy as np

    sys.path[:0] = [str(ROOT / "firmware/picpak/tools"), str(ROOT / "eink_studio/app")]
    import make_photo_tables
    from eink_studio.render import shades

    assert make_photo_tables.HEADER.read_text(encoding="utf-8") == make_photo_tables.header(), (
        "run firmware/picpak/tools/make_photo_tables.py"
    )
    with tempfile.TemporaryDirectory() as folder:
        photo = Path(folder) / "photo"
        photo.write_bytes(shades.pack_shades(np.random.default_rng(1).integers(0, 16, (300, 400))))
        assert (got := Host(path).ask(f"other {photo}")) == "0", f"a pulse for an unknown panel ({got})"
        assert (got := Host(path).ask(f"photo {photo}")) == "0", f"a photo goes wrong ({got})"
    print("a photo gets exactly the pulses that were tried, and after any failure four inks come first")


def check_lock(host):
    """The button of a frame in a child's room."""
    none, single, double, long, setup, original, moved = "0", 2, 3, 4, 5, 6, 1
    header = (ROOT / "firmware/picpak/main/button_gesture.h").read_text()
    names = re.findall(r"BTN_GESTURE_(\w+)", re.search(r"typedef enum \{(.*?)\} btn_gesture_t;", header, re.S)[1])
    assert names == ["NONE", "MOVED", "SINGLE", "DOUBLE", "LONG", "SETUP", "ORIGINAL"]
    day = 86400

    def press(gesture, now, cable=0):
        return host.ask(f"lock p {gesture} {cable} {now}")

    def visit(now, reached=1, wanted=1):
        return host.ask(f"lock v {reached} {wanted} {now}")

    host.ask("lock h 0 0 0")  # just started: the app has not asked for a lock yet
    for gesture in (single, double, long, setup, original):
        assert press(gesture, 100) == str(gesture), "without a lock every press counts"
    assert visit(200) == "1"
    for gesture in (long, setup, original):
        assert press(gesture, 300) == none, "holding does nothing"
        assert press(gesture, 300, cable=1) == str(gesture), "but it does on a computer"
    assert press(moved, 300) == str(moved), "moving the frame is not a press"
    assert press(single, 300) == str(single)
    assert [press(g, t) for g, t in ((single, 301), (double, 330), (single, 359))] == [none] * 3
    assert press(double, 360) == str(double), "a minute after the last one that counted, not the last one"
    assert press(single, 365, cable=1) == str(single)
    # The app is away. Every visit fails, and the lock has to open at some time.
    assert visit(1000, reached=0) == "1"
    assert visit(1000 + day - 1, reached=0) == "1" and press(setup, 1000 + day - 1) == none
    assert press(setup, 1000 + day) == str(setup) and press(original, 1000 + day) == str(original)
    assert visit(2000 + day) == "1" and press(setup, 2001 + day) == none, "it is back"
    assert visit(9000 + 3 * day) == "1" and press(setup, 9001 + 3 * day) == none, "a long sleep is not being away"
    assert visit(9100 + 3 * day, wanted=0) == "0" and press(setup, 9101 + 3 * day) == str(setup)
    print("the child lock stops holding and quick presses, and never locks anyone out")


def check_away(host):
    """The mark on an image that nobody updated for a day."""
    day = 86400
    assert host.ask(f"away 0 {9 * day}") == "0", "the app answers"
    assert [host.ask(f"away 1000 {1000 + n}") for n in (0, day - 1, day)] == ["0", "0", "1"]
    sys.path.insert(0, str(ROOT / "eink_studio/app"))
    from eink_studio.render import unpack

    black, white, red = 0, 1, 3
    codes = unpack(bytes.fromhex(host.ask("mark 255")))  # on a red image
    rows = [codes[y * 400 : (y + 1) * 400] for y in range(300)]
    dots = {(x, y): rows[y][x] for y in range(300) for x in range(400) if rows[y][x] != red}
    left, top = min(x for x, _ in dots), min(y for _, y in dots)
    side = max(x for x, _ in dots) - left + 1
    assert (left + side, top + side) == (400 - 8, 300 - 8), "beside the border of the child lock"
    assert max(y for _, y in dots) - top + 1 == side and set(dots.values()) == {black, white}
    turned = {(left + side - 1 - (y - top), top + (x - left)): code for (x, y), code in dots.items()}
    assert turned == dots, "the same whichever way the frame hangs"
    edge = [code for (x, y), code in dots.items() if (x + 1, y) not in dots or (x, y + 1) not in dots]
    assert set(edge) == {white}, "readable on a dark image"
    print("an image that nobody updated for a day gets a mark")


def check_restarts(host):
    for story, end in {
        "": "- start 0 0",
        "5p": "panic draw 1 0",
        "1w": "watchdog wifi 1 0",
        "2s": "stuck app 1 0",
        "5b": "power draw 1 0",
        "5pt": "- draw 0 0",  # the app knows
        "5p1p": "panic wifi 2 600",
        "5p5p5p": "panic draw 3 3600",
        "5p5p5p5p5p5p": "panic draw 6 21600",
        "5p5p.5p": "panic draw 3 0",  # a wake in between went well
        "5p5ps": "stuck start 3 3600",
        "5pn": "panic draw 1 0",  # an ordinary start in between keeps what is not told yet
        "5p5po": "panic start 1 0",  # damaged memory: only what is certain
    }.items():
        assert host.ask(f"crash {story or 'n'}") == end, (story, host.ask(f"crash {story or 'n'}"))
    print("a restart is remembered until the app knows it, and one that keeps coming back spares the battery")


def check_clock(host):
    """The clock goes on in the frame's sleep, although every start measures another length for one count."""
    code = "".join(p.read_text() for p in (ROOT / "firmware/picpak/main").glob("*.c"))
    assert "esp_rtc_get_time_us" not in code and "gettimeofday" not in code, "that one jumps, see slow_clock.h"
    a_day = 86400 * 136_000
    for days in (0.01, 1, 30, 400):
        counts, passed = int(days * a_day), 0.0
        host.ask("clock 0 3855059")
        began = before = int(host.ask(f"clock {counts} 3855059"))
        theirs = []
        for start in range(200):
            length = int(3855059 * (1 + 0.01 * ((start * 37) % 21 - 10) / 10))   # up to 1% off
            slept = (30, 208, 600, 5, 86400)[start % 5]
            counts += int(slept * 1e6 / (length / 2**19))
            passed += slept
            now = int(host.ask(f"clock {counts} {length}"))
            assert abs(now - before - slept * 1e6) < 100, (days, start, now - before)
            theirs.append(abs(counts * length / 2**19 - before - slept * 1e6) / 1e6)
            before = now
        assert abs((before - began) / 1e6 - passed) < 1
        assert days < 1 or max(theirs) > 60, "what this is for: the clock of ESP-IDF jumps minutes here"
    assert int(host.ask("clock 5 3855059")) == before, "a counter that began again does not turn the clock back"


def check_ahead(host):
    """The list of what comes next, made by the app and read by the frame."""
    import json
    import tempfile
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    sys.path.insert(0, str(ROOT / "eink_studio/app"))
    from eink_studio import ahead

    assert re.search(r"PLAN_TURNS\s+(\d+)", (ROOT / "firmware/picpak/main/plan_core.h").read_text())[1] == str(ahead.TURNS)
    now = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory() as folder:
        settings = SimpleNamespace(data_dir=Path(folder))
        home = ahead.folder(settings, "wall")
        home.mkdir(parents=True)

        def plan(minutes, repeat=0, now_s=5000, name="0123abcd"):
            images = [hashlib.sha256(bytes([i % 7])).hexdigest()[:32] for i in range(len(minutes))]
            turns = [
                {"at": (now + timedelta(minutes=m)).isoformat(), "image": image, "photo16": i % 2 == 1}
                for i, (m, image) in enumerate(zip(minutes, images))
            ]
            (home / "plan.json").write_text(json.dumps({"turns": turns, "repeat_s": repeat}))
            data = ahead.packed(settings, "wall", now)
            return host.ask(f"plan {name} {now_s} {data.hex()}"), [f'"{i}"' for i in images], data

        def late(minutes):
            return minutes * 60 + min(10 + minutes * 60 // 100, 120)

        ok, images, data = plan([10, 70, 130])
        assert ok == "ok"
        assert host.ask("turn 5000") == f"- {late(10)}"
        assert host.ask(f"turn {5000 + late(10) - 1}") == "- 1"
        assert host.ask(f"turn {5000 + late(10)}") == f"{images[0]} {late(70) - late(10)}"
        assert host.ask(f"turn {5000 + late(10)}") == f"- {late(70) - late(10)}", "a turn is given once"
        assert host.ask(f"turn {5000 + late(130) + 9}") == f"{images[2]} 0", "the last one when it missed some"
        assert host.ask("turn 900000") == "- 0"

        # The timer wakes the frame a little early. It shows the turn then, but never before the app does.
        for minutes in (1, 5, 20, 60, 24 * 60, 9 * 24 * 60):
            at, slept = 5000 + late(minutes), late(minutes) * 99 // 100 - 1
            early = int(host.ask(f"soon {slept}"))
            for clock, comes in ((at - early - 1, False), (at - early, True)):
                ok, images, data = plan([minutes, minutes + 70])
                got = host.ask(f"turn {clock + early}").split()[0]
                assert got == (images[0] if comes else "-"), (minutes, clock, got)
            assert at - early > 5000 + minutes * 60, f"ahead of the app after {minutes} minutes"
            if minutes <= 60:
                assert 5000 + slept >= at - early, f"half a minute late after {minutes} minutes"

        # A visit began just before a turn and ended after it: the turn still comes.
        plan([10, 70, 130])
        assert host.ask(f"turn {5000 + late(10) - 1}") == "- 1"
        assert host.ask(f"turn {5000 + late(10) + 25}") == f"{images[0]} {late(70) - late(10) - 25}"

        every = [60 * n for n in range(1, 49)]
        ok, images, data = plan(every, repeat=48 * 3600)
        assert ok == "ok" and len(data) == 1016
        week = 5000 + late(60) + 7 * 86400 + 200
        got, wait = host.ask(f"turn {week}").split()
        assert got == images[(7 * 24) % 48] and 0 < int(wait) <= 3700, (got, wait)
        plan(every, repeat=48 * 3600)
        assert host.ask("cut 2") == "2"
        assert host.ask("turn 90000000") == f"{images[1]} 0", "a list that was cut does not start again"
        for wrong in (data[:-1], data + b"0", b"\2" + data[1:], b"\1\x31" + data[2:], data[:7], data[:4] + bytes([0, 0, 0, 9]) + data[8:]):
            assert host.ask(f"plan 0123abcd 5000 {wrong.hex()}") == "refused"
            assert host.ask("turn 90000000") == "- 0"
    print("the frame goes on with a playlist as the app planned it, also when the app stays away")


def main():
    host, rounds = Host(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 300
    started = time.monotonic()
    # Enough rounds to meet numbers that start with a zero byte, where such code usually goes wrong.
    for i in range(rounds):
        code = f"{(i * 7919) % 1000000:06d}"
        host.ask(f"start {code} 5")
        session = connect(host, code)
        assert session, f"round {i}: the right code was refused"
        for text in (b'{"op":"status"}', b"x" * 300):
            assert session.decrypt(host.send("app", session.encrypt(text))) == text
    print(f"{rounds} sessions with the right code, {time.monotonic() - started:.0f} s")

    host.ask("start 123456 5")
    assert all(connect(host, "123457") is None for _ in range(5))
    assert connect(host, "123456") is None, "still open after five wrong codes"
    print("closed after five wrong codes")

    session = None
    host.ask("start 123456 5")
    session = connect(host, "123456")
    sealed = bytearray(session.encrypt(b"hello"))
    sealed[0] ^= 1
    assert host.send("app", bytes(sealed)) is None
    print("a changed message is refused")

    zero, prime = bytes(s.SIZE), s.padded(s.PRIME)
    for name, key in (("zero", zero), ("prime", prime)):
        host.ask("start 123456 5")
        assert not rigged(host, key), f"in without the code ({name})"
    host.ask("start 123456 5")
    host.ask("raw")
    print("rigged key refused; without our check:", "gets in" if rigged(host, prime) else "also refused")

    for serial, name in (
        ("D6AB12R", "picpak-red-339e"),
        ("D2AB12N", "picpak-black-339e"),
        ("-", "picpak-339e"),
    ):
        assert host.ask(f"name {serial} 02000000339e") == name
    print("the name in the router follows the colour")

    assert host.ask("vault") == "0", "the original program can get lost"
    print("the original program survives a power cut at every step")
    assert host.ask("images") == "0", "the kept image or a photo can get lost"
    print("the kept image survives a power cut at every step, and photos stay")
    check_screens(host)
    check_photos(sys.argv[1])
    check_presses(host)
    check_knocks(host)
    check_visits(host)
    check_lock(host)
    check_away(host)
    check_restarts(host)
    check_clock(host)
    check_ahead(host)
    check_updates(host)


if __name__ == "__main__":
    main()
