"""The server that Wi-Fi frames talk to, on a port of its own.

The app itself has no login of its own (Home Assistant guards it), so it must not be reachable from the
network. This server only knows the few requests a frame makes, and answers with content only to a frame
that was added in the app.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from . import (
    __version__,
    add_by_button,
    ahead,
    battery_log,
    child_lock,
    frame_network,
    frame_restarts,
    groups,
    insights,
    low_battery,
    on_panel,
    panel_marks,
    photo16,
    scheduler,
    status_screen,
    wifi_frames,
)
from .bluetooth_visits import Visits
from .config import Settings
from .devices import (
    checkin,
    count_delivery,
    get_device,
    get_device_state,
    image_path,
    list_devices,
    update_device,
)
from .frame_updates import Updates
from .on_panel import etag_of
from .render import FRAME_BYTES, render_flat
from .render.identify import identify_image
from .render.updating import with_updating_label
from .start_screen import start_screen

_LOGGER = logging.getLogger(__name__)
MAX_BODY = 4096
DOWNLOAD_FOR = 120
PHOTO16_WAIT = 6  # seconds; the frame gives up after 10
# Shown when asked for, and gone at the next check-in. What asks for it is in the screen, or in add_by_button.py.
ONCE = {"identify": "identify", "status": "status_asked", "question": None}
# The presses this firmware reports, and the button setting each one follows. "double" is new in 0.1.7.
PRESSES = {"right": "single", "double": "double", "refresh": "long"}


async def _body(request: Request) -> dict:
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > MAX_BODY:
            raise HTTPException(413, "Too large")
    try:
        value = json.loads(data)
    except ValueError as err:
        raise HTTPException(400, "Not JSON") from err
    if not isinstance(value, dict):
        raise HTTPException(400, "Not an object")
    return value


def _number(value, low: int, high: int) -> int | None:
    return value if type(value) is int and low <= value <= high else None


def create_frame_app(
    settings: Settings,
    waiting: wifi_frames.Waiting,
    press,
    updates=None,
    pairing: groups.Pairing | None = None,
    questions: add_by_button.Questions | None = None,
) -> FastAPI:
    """`press(device_id, press, panel, ask)` does what a press on a frame is for. `panel` names the image that is on
    it, and `ask` says whether this visit can bring a question to it (see add_by_button.py)."""
    app = FastAPI(
        title="E-Ink Studio frames", version=__version__, docs_url=None, redoc_url=None, openapi_url=None
    )
    downloads: dict[str, dict] = {}
    updates = updates or Updates()
    pairing = pairing or groups.Pairing()
    questions = questions or add_by_button.Questions(settings, waiting)

    def screen_for(request: Request, frame_id: str) -> dict:
        scheme, _, key = request.headers.get("authorization", "").partition(" ")
        device_id = wifi_frames.device_for_key(settings, frame_id, key if scheme.lower() == "bearer" else "")
        if device_id:
            try:
                return get_device(settings, device_id)
            except HTTPException:
                wifi_frames.unlink(settings, device_id)
        raise HTTPException(401, "Unknown frame")

    async def handle_press(device: dict, name, event_id, panel, ask: bool = True) -> dict:
        """Do a press once, also when the frame reports it twice."""
        gesture = PRESSES.get(name)
        event_id = _number(event_id, 0, 2**32 - 1)
        if gesture is None or event_id is None or device.get("removing"):
            return device
        if device.get("last_button_event") == event_id:
            return device
        update_device(settings, device["id"], {"last_button_event": event_id})
        try:
            await press(device["id"], gesture, panel, ask)
        except HTTPException as err:  # the frame still gets its image when the action fails
            _LOGGER.warning("Button action on %s failed: %s", device["name"], err.detail)
        return get_device(settings, device["id"])

    def take_knock(device: dict, ago_ms, strength) -> None:
        """This frame was tapped against something: another frame, if that tells the same. From firmware 0.1.18."""
        ago_ms = _number(ago_ms, 0, 600_000)
        if ago_ms is None or device.get("removing"):
            return
        awaited = pairing.knocked(device["id"], ago_ms / 1000)
        # How hard, because the limits in the firmware come from a computer (firmware/picpak/main/knock.h).
        _LOGGER.info(
            "%s felt a knock %d ms ago, of %s mg%s",
            device["name"],
            ago_ms,
            _number(strength, 0, 20_000),
            "" if awaited else "; nobody is making a group",
        )

    def hears_knocks() -> bool:
        """Only a frame that has another one to knock against needs to listen for it."""
        ours = [d for d in list_devices(settings) if wifi_frames.is_wifi_frame(d) and not d.get("removing")]
        return len(ours) > 1

    def caught_up(device: dict, held) -> dict:
        """Its group went on, and this frame shows that already, by itself: so a press on it is for the next one."""
        now = current_frame(device) if device.get("follows") else None
        if now is None or now[1] in ONCE or held != etag_of(now[0]):
            return device
        return update_device(settings, device["id"], {"follows": None})

    def up_to_date(device: dict) -> dict:
        """The frame sleeps after this, so what is due now should not wait for the next round of the app."""
        if device.get("removing"):
            return device
        scheduler.play(settings, datetime.now().astimezone())
        return get_device(settings, device["id"])

    def current_frame(device: dict) -> tuple[bytes, str | None] | None:
        """What the frame should show, and which state of the screen that is."""
        if device.get("removing"):
            return render_flat(bytes([255]) * (400 * 300 * 3)).frame, "removing"
        question = questions.shown(device["id"])
        if question:
            return question, "question"
        path = image_path(settings, device["id"], "frame.bin")
        if device.get("identify"):
            data, shown = render_flat(identify_image(*device["identify"]).tobytes()).frame, "identify"
        elif device.get("status_asked"):
            data, shown = status_screen.frame(settings, device, datetime.now().astimezone()), "status"
        elif path.is_file():
            data, shown = path.read_bytes(), get_device_state(settings, device["id"]).get("updated_at")
        else:
            start = start_screen(settings, device)
            if start is None:
                return None
            data, shown = start.frame, None
        # The frame draws this first and fetches the firmware after it.
        if shown not in ONCE and len(data) == FRAME_BYTES:
            if updates.starts_now(device):
                data = with_updating_label(data, device["settings"].get("orientation") == "portrait")
            data = panel_marks.marked(device, data)
        return panel_marks.turned(device, data), shown

    def in_shades(device: dict, shown: str | None, data: bytes | None) -> bytes | None:
        """`data`, the photo in 16 shades, as this frame gets it. None when it should show something else first."""
        on_screen = shown == get_device_state(settings, device["id"]).get("updated_at")
        if data is None or not on_screen or updates.starts_now(device):
            return None
        return panel_marks.turned(device, panel_marks.marked(device, data))

    async def next_turns(device: dict, able: bool, patience: float) -> dict | None:
        """What comes next on this screen, for a frame that shows it by itself. See ahead.py."""
        if device.get("removing") or device.get("identify") or device.get("status_asked"):
            return None
        if updates.starts_now(device) or questions.shown(device["id"]):
            return None
        try:
            now = datetime.now().astimezone()
            return await asyncio.to_thread(ahead.make, settings, device["id"], now, able, patience)
        except Exception:  # noqa: BLE001 - it gets its image, and comes back for the next one
            _LOGGER.exception("Could not look ahead for %s", device["name"])
            return None

    def delivered(
        device_id: str, shown: str | None, image: bytes | None, after_report: bool, in_16: bool = False
    ) -> None:
        """`image`: what the frame draws now; None when it had it already."""
        got = {"sent_state": shown, "sent_photo16": in_16}
        if ONCE.get(shown):  # the next check-in brings its content back
            got[ONCE[shown]] = None
        device = update_device(settings, device_id, got)
        scheduler.frame_has(settings, device_id, shown)
        if image:
            on_panel.sent(settings, device_id, image, device["settings"]["rotate_180"], after_report)
            count_delivery(settings, device_id, shown)

    @app.get("/")
    async def hello() -> dict:
        return {"service": "E-Ink Studio frames"}

    @app.post("/api/v1/device/discover")
    async def discover(request: Request) -> dict:
        payload = await _body(request)
        mac = wifi_frames.valid_mac(payload.get("mac"))
        if mac is None or payload.get("kind") not in wifi_frames.KINDS:
            raise HTTPException(422, "Unknown kind of frame")
        given = wifi_frames.hand_out_key(settings, mac)
        if given:
            waiting.drop(mac)
            frame_id, key = given
            return {"registered": True, "device_id": frame_id, "device_token": key}
        retry = waiting.note(
            mac,
            str(payload.get("device_id", ""))[:32],
            str(payload.get("fw_version", ""))[:20],
            wifi_frames.valid_serial(payload.get("serial")),
        )
        return {"registered": False, "discovered": True, "device_token": None, "retry_after_s": retry}

    @app.post("/api/v1/device/register")
    async def register() -> Response:
        # Pairing codes are not used here: the frame drops the code and announces itself instead.
        return JSONResponse({"status": 403, "error": "add this frame in E-Ink Studio"}, 403)

    @app.get("/api/v1/device/{frame_id}/frame")
    async def frame(request: Request, frame_id: str) -> Response:
        device = screen_for(request, frame_id)
        query = request.query_params
        held = request.headers.get("if-none-match")

        def number(name: str) -> int | None:
            text = query.get(name, "")
            return int(text) if text.isascii() and text.isdigit() else None

        take_knock(device, number("knock_ms"), number("knock_mg"))  # first, because the rest can take a while
        device = caught_up(device, held)
        device = await handle_press(device, query.get("button"), number("button_event_id"), held)
        # A knock is no answer: whoever reaches for the button may bump the frame, and then the question has to stay.
        if not query.get("button") and not query.get("knock_ms"):
            questions.over(device["id"], held)
        device = up_to_date(device)
        now = current_frame(device)
        if now is None:
            return Response(status_code=204)
        able = query.get("photo16") == "1"
        coming = None
        if query.get("ahead") == "1":  # after a press or a knock someone waits for the frame
            hurry = query.get("button") or query.get("knock_ms")
            coming = await next_turns(device, able, 0.3 if hurry else 2.5)
        more = {"X-Ahead": coming["name"]} if coming else {}
        data, shown = now
        if len(data) != FRAME_BYTES:
            _LOGGER.error("The image for %s has the wrong size", device["name"])
            return Response(status_code=204)
        # The frame asks for 16 shades only when it can draw them right now. What it already has stays good.
        photo = await photo16.wait_for(settings, device, PHOTO16_WAIT if able else 0)
        photo = in_shades(device, shown, photo)
        in_16 = photo is not None and (able or held == etag_of(photo))
        if in_16:
            data = photo
        etag = etag_of(data)
        if held == etag:
            update_device(settings, device["id"], {"sent_state": shown, "sent_photo16": in_16})
            scheduler.frame_has(settings, device["id"], shown)
            on_panel.has(settings, device["id"], data, device["settings"]["rotate_180"])
            return Response(status_code=304, headers={"ETag": etag, **more})
        # The firmware downloads the image without its key, so the address itself is the secret.
        for name in [
            n for n, d in downloads.items() if d["until"] < time.monotonic() or d["id"] == device["id"]
        ]:
            del downloads[name]
        name = secrets.token_urlsafe(24)
        downloads[name] = {
            "id": device["id"],
            "data": data,
            "shown": shown,
            "in_16": in_16,
            "until": time.monotonic() + DOWNLOAD_FOR,
        }
        answer = {"url": f"/api/v1/image/{name}", **({"photo16": True} if in_16 else {})}
        return JSONResponse(answer, headers={"ETag": etag, **more})

    @app.get("/api/v1/device/{frame_id}/ahead")
    async def turns(request: Request, frame_id: str) -> Response:
        device = screen_for(request, frame_id)
        data = ahead.packed(settings, device["id"], datetime.now().astimezone())
        if data is None:
            raise HTTPException(404, "Nothing is known ahead")
        return Response(data, media_type="application/octet-stream")

    @app.get("/api/v1/device/{frame_id}/ahead/{name}")
    async def turn_image(request: Request, frame_id: str, name: str) -> Response:
        device = screen_for(request, frame_id)
        data = ahead.image(settings, device["id"], name)
        if data is None:
            raise HTTPException(404, "This image is no longer available")
        return Response(data, media_type="application/octet-stream")

    @app.get("/api/v1/image/{name}")
    async def image(name: str) -> Response:
        found = downloads.get(name)
        if found is None or found["until"] < time.monotonic():
            raise HTTPException(404, "This image is no longer available")
        delivered(found["id"], found["shown"], found["data"], after_report=False, in_16=found["in_16"])
        return Response(found["data"], media_type="application/octet-stream")

    @app.get("/api/v1/device/{frame_id}/firmware")
    async def firmware(request: Request, frame_id: str) -> Response:
        """One part of the firmware, for a frame whose update was asked for in the app."""
        device = screen_for(request, frame_id)
        text = request.query_params.get("part", "")
        number = int(text) if text.isascii() and text.isdigit() and len(text) < 5 else -1
        update = updates.for_screen(device)
        data = updates.part(number) if number >= 0 else b""
        if not data or not update or update["state"] not in ("waiting", "installing"):
            raise HTTPException(404, "There is no firmware for this frame")
        changed = updates.after_part(device, number)
        if changed:
            update_device(settings, device["id"], {"firmware_update": changed})
        return Response(data, media_type="application/octet-stream")

    @app.post("/api/v1/device/{frame_id}/status")
    async def status(request: Request, frame_id: str) -> dict:
        device = screen_for(request, frame_id)
        payload = await _body(request)
        take_knock(device, payload.get("knock_ms"), payload.get("knock_mg"))
        # This visit asked for its image before, so a question would come too late for it.
        device = await handle_press(
            device, payload.get("button"), payload.get("button_event_id"), payload.get("etag"), ask=False
        )
        return take_report(device, payload, "wifi")

    def take_report(device: dict, payload: dict, over: str, coming: dict | None = None) -> dict:
        """`coming`: what comes next on this screen, for a visit that cannot bring a new list of it."""
        labelled, marks = updates.starts_now(device), panel_marks.marks(device)
        # On the panel now, or in this visit: the frame should not sleep on its status for hours.
        on_status = device.get("sent_state") == "status" or bool(device.get("status_asked"))
        on_question = device.get("sent_state") == "question" or questions.shown(device["id"]) is not None
        seen = {"rssi": _number(payload.get("rssi"), -127, 0), "last_link": over}
        seen["bluetooth"] = payload.get("bluetooth") is True or over == "bluetooth"
        seen["double_press"] = payload.get("double_press") is True
        # Its panel can show 16 shades. "stopped": drawing them went wrong too often, see epd_photo.c. The
        # answer to this report makes a frame forget that when the setting is off.
        seen["photo16"] = payload.get("photo16") is True
        seen["photo16_stopped"] = payload.get("photo16_stopped") is True and device["settings"]["photo16"]
        seen["child_lock"] = child_lock.reported(device, payload, over)
        # It feels a tap against another frame; like the lock, a visit over Bluetooth can leave that out.
        seen["feels_knocks"] = payload.get("knock") is True or (
            over == "bluetooth" and device.get("feels_knocks") is True
        )
        battery = _number(payload.get("battery_pct"), 0, 100)
        # Older firmware only knows the percentage.
        seen["battery_mv"] = _number(payload.get("battery_mv"), 1, 9999)
        seen["usb_host"] = payload.get("usb_host") is True
        charging = payload.get("charging")  # from firmware 0.1.12
        seen["charging"] = charging if isinstance(charging, bool) else None
        if battery is not None:
            seen["battery_percent"] = battery
            seen["battery_low"] = low_battery.after(
                device.get("battery_low") is True, battery, seen["charging"]
            )
            moves = _number(payload.get("moves"), 0, 999)
            pins = payload.get("pins")
            if not (
                isinstance(pins, list)
                and len(pins) == 4
                and all(_number(p, -1, 5000) is not None for p in pins)
            ):
                pins = None
            jolt = _number(payload.get("jolt_mg"), 1, 20_000)
            if jolt:  # also when it took none of them for a knock
                _LOGGER.info("%s listened for a knock; the strongest jolt was %d mg", device["name"], jolt)
            battery_log.record(
                settings, device["id"], battery, seen["battery_mv"], seen["usb_host"], moves, pins, jolt
            )
            insights.battery(settings, device["id"], battery, seen["charging"])
        seen["on_panel"] = on_panel.reported(device.get("on_panel"), payload)
        seen["network"] = frame_network.reported(payload)
        seen["restarts"] = frame_restarts.take(settings, device, payload)
        # Of the visit before this one; a visit over Bluetooth leaves it out when there is much to tell.
        seen["awake_ms"] = _number(payload.get("awake_ms"), 1, 3_600_000) or device.get("awake_ms")
        mine = seen["ahead"] = ahead.reported(settings, device, payload)
        outdated = over == "bluetooth" and bool(mine)
        outdated = outdated and not ahead.goes_on(mine, coming, datetime.now().astimezone())
        if outdated:
            mine = seen["ahead"] = None
        version = payload.get("fw_version")
        if isinstance(version, str) and version:
            seen["firmware"] = {"mode": wifi_frames.MODE, "version": version[:20]}
        update_device(settings, device["id"], seen)
        if device.get("removing"):
            if device.get("sent_state") != "removing":  # it has not had the blank image yet
                return {"next_poll_s": 60, "server_time": int(time.time())}
            checkin(settings, device["id"])
            wifi_frames.unlink(settings, device["id"])
            return {"next_poll_s": 86400, "server_time": int(time.time())}
        device = checkin(settings, device["id"])
        now = datetime.now().astimezone()
        until = datetime.fromisoformat(mine["until"]) if mine and mine["until"] else None
        change = scheduler.next_change(settings, device["id"], now, (until,) if mine else None)
        seconds = wifi_frames.next_wake(device["settings"], now, *change, by_itself=bool(mine))
        remember, offer = updates.after_report(device, payload.get("update_error"))
        if labelled and not offer:
            seconds = min(seconds, 60)  # it stopped: come back soon for the image without the label
        if marks != panel_marks.marks(device):
            # The image went out before this report, so still with the border or battery icon of before.
            seconds = min(seconds, 60)
        if on_status:
            seconds = min(seconds, status_screen.STAYS_FOR)
        if on_question:
            seconds = min(seconds, add_by_button.STAYS_FOR)
        wishes = frame_network.wishes(settings, device, payload)
        network = wishes.get("network")
        if network and "box" not in network and device.get("network_asked") != network["id"]:
            seconds = min(seconds, 60)  # it makes a key for the box now, and tells it at the next visit
        update_device(
            settings,
            device["id"],
            {
                "next_checkin": wifi_frames.expected_at(seconds),
                "firmware_update": remember,
                "network_asked": network["id"] if network else None,
            },
        )
        frame_network.forget_password(settings)
        return {
            **({"update": offer} if offer else {}),
            **({"ahead": False} if outdated else {}),  # it should forget what it has
            **({"grouping": True} if pairing.listening() else {}),  # so a knock was not in vain
            "config": {
                "sleep_interval_s": device["settings"]["checkin_minutes"] * 60,
                "connection": device["settings"]["connection"],
                # Without it the frame need not wait for a second press.
                "double_press": device["settings"]["button"]["double"]["action"] != "none",
                "photo16": device["settings"]["photo16"],
                "child_lock": device["settings"]["child_lock"],
                "knock": hears_knocks(),
                **wishes,
            },
            "next_poll_s": seconds,
            "server_time": int(time.time()),
        }

    async def bluetooth_visit(device_id: str, report: dict) -> tuple[dict, bytes, dict]:
        """Everything a visit over Wi-Fi does in several requests, at once."""
        take_knock(get_device(settings, device_id), report.get("knock_ms"), report.get("knock_mg"))
        panel = report.get("etag")
        device = caught_up(get_device(settings, device_id), panel)
        device = await handle_press(device, report.get("button"), report.get("button_event_id"), panel)
        if not report.get("button") and report.get("knock_ms") is None:
            questions.over(device_id, panel)
        device = up_to_date(device)
        now, image, remember = current_frame(device), b"", {}
        etag = None
        if now and len(now[0]) == FRAME_BYTES:
            etag, remember = etag_of(now[0]), {"shown": now[1], "image": None, "in_16": False}
            photo, there = in_shades(device, now[1], photo16.ready(settings, device)), None
            if photo is not None and report.get("etag") == etag_of(photo):
                there, remember["in_16"] = photo, True  # it came over Wi-Fi; Bluetooth is too slow for it
            elif report.get("etag") == etag:
                there = now[0]
            else:
                image = remember["image"] = now[0]
            if there is not None:
                on_panel.has(settings, device_id, there, device["settings"]["rotate_180"])
                device = get_device(settings, device_id)
        coming = await next_turns(device, True, 1) if report.get("ahead") else None
        answer = take_report(device, report, "bluetooth", coming)
        return {**answer, **({"etag": etag} if image else {})}, image, remember

    def bluetooth_delivered(device_id: str, remember: dict) -> None:
        if "shown" in remember:
            try:
                delivered(
                    device_id,
                    remember["shown"],
                    remember["image"],
                    after_report=True,
                    in_16=remember["in_16"],
                )
            except HTTPException:
                pass  # removed in the meantime

    app.state.visits = Visits(settings, bluetooth_visit, bluetooth_delivered)
    return app
