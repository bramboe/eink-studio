from __future__ import annotations

import asyncio
import base64
import functools
import time
import uuid
import re
from datetime import datetime, timedelta, timezone

from fastapi import Body, HTTPException
import io

from fastapi.responses import FileResponse, Response

from eink_studio import (
    activity,
    add_by_button,
    battery_log,
    frame_network,
    groups,
    insights,
    on_panel,
    panel_marks,
    photo16,
    playlist_turns,
    together,
    wifi_frames,
)
from eink_studio.config import Settings
from eink_studio.schedule import (
    _write as _write_schedule,
    list_playlists,
    list_rules,
)
from eink_studio.devices import (
    count_delivery,
    CHECKIN_MINUTES,
    display_item,
    clear_display,
    get_device,
    get_device_state,
    image_path as device_image_path,
    list_devices as get_devices,
    create_simulated_device,
    frame_colour,
    frame_name,
    remember_colour,
    default_preferences,
    update_device,
    update_settings,
    remember_frame_slot,
    remove_device,
    reorder_devices,
    checkin,
    colour_from_serial,
    frame_slot,
    set_assignment,
    set_assignments,
)
from eink_studio.frame_updates import Updates
from eink_studio.panels import (
    ORIENTATIONS,
    default_colour_style,
    photo_style_compare,
    save_default_colour_style,
)
from eink_studio.render import COLOUR_STYLES, UNKNOWN_STYLE, render_flat
from eink_studio.render.identify import identify_image
from eink_studio.start_screen import app_address, save_app_address, start_screen, start_version

from fastapi import APIRouter
from eink_studio.designs_store import _design_path, _read_design, _save_simulator_state
from eink_studio import ha_client
from eink_studio.refresh import redraw_worded_items, refresh_shown
from eink_studio.render import words
from eink_studio.storage import _read_json
from eink_studio.scheduler import (
    _detach_devices_from_playlists,
    _test_rule,
    dismiss,
    message_on,
    no_longer_waiting,
)


def build_router(
    settings: Settings,
    waiting: wifi_frames.Waiting | None = None,
    updates: Updates | None = None,
    pairing: groups.Pairing | None = None,
    questions: add_by_button.Questions | None = None,
):
    waiting = waiting or wifi_frames.Waiting()
    updates = updates or Updates()
    pairing = pairing or groups.Pairing()
    questions = questions or add_by_button.Questions(settings, waiting)
    router = APIRouter()

    def read_item(design_id: str) -> dict | None:
        return _read_json(settings.data_dir / "designs" / design_id / "design.json", None)

    @router.get("/api/devices")
    async def list_devices() -> list[dict]:
        """Return the ordered screen inventory and last known display state."""
        screens = get_devices(settings)
        positions = _read_json(settings.data_dir / "playback.json", {})
        overrides = together.overrides(settings)
        companies = together.companies(screens, overrides)
        playlists = {p["id"]: p for p in list_playlists(settings)}
        address = app_address(settings)
        read_once = functools.cache(read_item)
        for screen in screens:
            screen["start_image"] = None if screen["current_item"] else start_version(address, screen)
            active = overrides.get(screen["id"])
            screen["override"] = active
            screen["update"] = updates.for_screen(screen)
            screen["on_panel"] = on_panel.now(screen)
            assignment = (active or {}).get("assignment") or screen.get("assignment") or {}
            playlist = playlists.get(assignment.get("playlist_id"))
            company = companies.get(screen["id"]) or [screen]
            if playlist:
                screen["paused"] = any(other.get("paused") for other in company)
                pace = together.paced(playlist, company)
                record = positions.get("screens", {}).get(screen["id"], {})
                if record.get("playlist_id") != playlist["id"]:
                    record = positions.get(playlist["id"], {})
                shown = (screen.get("current_item") or {}).get("id")
                if active:  # what the playlist returns to
                    place = playlist_turns.current_index(playlist, record, None)
                    shown = None if place is None else playlist["design_ids"][place]
                following = None
                if playlist["enabled"] and playlist["design_ids"] and not screen.get("paused"):
                    following = playlist_turns.coming_up(
                        pace, read_once, record, shown, datetime.now().astimezone()
                    )
                screen["playback"] = {
                    "index": playlist_turns.current_index(playlist, record, shown) or 0
                    if playlist["design_ids"]
                    else 0,
                    "next_at": following[0].isoformat() if following else None,
                    "next_id": following[1] if following else None,
                    # Who goes along, and the least time an item gets when a frame checks in too rarely for less.
                    "screens": [other["id"] for other in company],
                    "at_least_s": None if pace is playlist else pace["interval_seconds"],
                }
        return screens

    @router.post("/api/devices/{device_id}/firmware-update")
    async def ask_for_update(device_id: str):
        """The frame hears of it at its next visit, and only then something happens."""
        update = updates.for_screen(get_device(settings, device_id))
        if not update or update["how"] != "wifi":
            raise HTTPException(409, "There is no firmware update for this screen")
        if update["state"] not in ("waiting", "installing"):
            update_device(settings, device_id, {"firmware_update": updates.ask()})
        return updates.for_screen(get_device(settings, device_id))

    @router.post("/api/firmware-updates")
    async def ask_for_all_updates() -> dict:
        """Ask for every frame that can update itself now. One that failed is left alone: its reason comes first."""
        asked = []
        for screen in get_devices(settings):
            update = updates.for_screen(screen)
            if not update or update["how"] != "wifi" or screen.get("removing"):
                continue
            if update["state"] is None and not update["charge_first"]:
                update_device(settings, screen["id"], {"firmware_update": updates.ask()})
                asked.append(screen["id"])
        return {"asked": asked}

    @router.delete("/api/devices/{device_id}/firmware-update")
    async def cancel_update(device_id: str):
        update = updates.for_screen(get_device(settings, device_id))
        if update and update["state"] == "installing" and update["progress"] is not None:
            raise HTTPException(409, "The frame is already installing it")
        update_device(settings, device_id, {"firmware_update": None})
        return {"ok": True}

    def place_of(device_id, playlist):
        record = _read_json(settings.data_dir / "playback.json", {}).get("screens", {}).get(device_id, {})
        return record if record.get("playlist_id") == playlist["id"] else {}

    def go_along(device_id) -> list[str]:
        """This screen and the others of its group that go through the playlist with it."""
        return [screen["id"] for screen in together.company(settings, device_id)]

    def go_to(device_ids, place, pressed=None, press=None):
        """Put these screens at this place in their playlist. `pressed`: the one whose button asked for it."""
        design, away = _read_design(_design_path(settings, place["item"])), together.overrides(settings)
        in_group = len(go_along(device_ids[0])) > 1
        for id_ in device_ids:
            via = None
            if pressed:  # the others go along, as the playlist itself would take them
                via = {"press": press} if id_ == pressed else {"playlist_id": place["playlist_id"]}
            if id_ not in away:
                display_item(settings, id_, design, via=via)
            if in_group and wifi_frames.is_wifi_frame(get_device(settings, id_)):
                # It shows this at its next visit. When that is a press, the button does not go on once more.
                update_device(settings, id_, {"follows": None if id_ == pressed else place["last_at"]})
        path = settings.data_dir / "playback.json"
        positions = _read_json(path, {})
        positions.setdefault("screens", {}).update(dict.fromkeys(device_ids, place))
        _write_schedule(path, positions)

    def start(device_ids, playlist):
        """Show the first item that may show now; the first of all when none may. Screens that join others in
        the playlist go on where those are."""
        there = [id_ for id_ in go_along(device_ids[0]) if id_ not in device_ids]
        place = next((place for id_ in there if (place := place_of(id_, playlist)).get("item")), None)
        if place is None:
            now = datetime.now().astimezone()
            place = playlist_turns.turn(playlist, read_item, {}, None, now)
            place = place or playlist_turns.place_record(playlist, 0, now)
        go_to(device_ids, place)

    def jump(device_id, playlist, index, by_hand=False) -> list[str]:
        """Go on from this item. Returns the screens that did."""
        ids, screens = playlist["design_ids"], go_along(device_id)
        if type(index) is not int or not 0 <= index < len(ids):
            raise HTTPException(422, "Choose an item in this playlist")
        now, before = datetime.now().astimezone(), place_of(device_id, playlist)
        go_to(screens, playlist_turns.place_record(playlist, index, now, before, by_hand))
        return screens

    @router.post("/api/devices/{device_id}/playback")
    async def control_playback(device_id: str, payload: dict = Body(...)):
        screen = next((d for d in await list_devices() if d["id"] == device_id), None)
        if screen is None:
            raise HTTPException(404, "Screen not found")
        action = payload.get("action")
        prior = (screen.get("override") or {}).get("assignment") or screen.get("assignment") or {}
        pl = next((p for p in list_playlists(settings) if p["id"] == prior.get("playlist_id")), None)
        if action == "temporary":
            item = _read_design(_design_path(settings, payload.get("item_id") or ""))
            duration = payload.get("duration")
            if duration == "next":
                next_at = (screen.get("playback") or {}).get("next_at")
                if not pl or not next_at:
                    raise HTTPException(422, "Choose a playing playlist first")
                seconds = max(
                    1, int((datetime.fromisoformat(next_at) - datetime.now(timezone.utc)).total_seconds())
                )
            elif duration in ("hour", "manual"):
                seconds = 3600 if duration == "hour" else "until_change"
            else:
                raise HTTPException(422, "Choose a duration")
            await _test_rule(
                settings,
                {
                    "id": "manual",
                    "design_id": item["id"],
                    "duration": seconds,
                    "target_device_ids": [device_id],
                },
            )
        elif action == "return" and (screen.get("override") or {}).get("until_press"):
            dismiss(settings, screen["override"]["rule_id"])
        elif action == "return" and screen.get("override"):
            path = settings.data_dir / "rule-runtime.json"
            runtime = _read_json(path, {})
            runtime.get("overrides", {}).pop(device_id, None)
            _write_schedule(path, runtime)
            await assign_screens({"device_ids": [device_id], "assignment": prior or None}, restore=True)
            if not prior:
                clear_display(settings, device_id)
            # The others of its group went on meanwhile, and it went along.
            if pl and pl["design_ids"] and len(screen["playback"]["screens"]) == 1:
                jump(device_id, pl, min(screen["playback"]["index"], len(pl["design_ids"]) - 1))
        elif action in ("pause", "resume") and pl:
            for id_ in go_along(device_id):
                update_device(settings, id_, {"paused": action == "pause"})
        elif action == "jump" and pl and not screen.get("override"):
            jump(device_id, pl, payload.get("index"), by_hand=True)
        else:
            raise HTTPException(422, "Action unavailable for this screen")
        return {"ok": True}

    async def c6_service(service, payload):
        result = await ha_client._ha_api_post(
            settings,
            "services/eink_studio/" + service,
            payload,
            return_response=True,
            timeout=160 if "frame" in payload else 25,
        )
        response = result.get("service_response") if isinstance(result, dict) else None
        if not isinstance(response, dict):
            raise HTTPException(502, "Update the E-Ink Studio integration and restart Home Assistant")
        return response

    identities: dict[str, tuple[float, dict]] = {}

    async def contact_frame(address: str, frame: bytes | None = None) -> dict:
        """Read a frame, or show an image on it, in the one slot that is ours."""
        payload = {"address": address}
        if frame is not None:
            payload["frame"] = base64.b64encode(frame).decode("ascii")
            slot = frame_slot(settings, address)
            if slot is not None:
                payload["slot"] = slot
        result = await c6_service("contact_c6", payload)
        if type(result.get("slot")) is int:
            # Also after a failure: the slot may have been written, and is ours to use again.
            remember_frame_slot(settings, address, result["slot"])
        if result.get("error"):
            raise HTTPException(502, result["error"])
        return result

    async def send_to_device(device: dict, frame: bytes) -> dict:
        result = await contact_frame(device["ble_address"], frame)
        seen = {"last_seen": datetime.now(timezone.utc).isoformat()}
        if result.get("battery_percent") is not None:
            seen["battery_percent"] = result["battery_percent"]
        update_device(settings, device["id"], seen)
        return result

    @router.get("/api/devices/discovered")
    async def discovered_screens():
        devices = get_devices(settings)
        by_mac = {(d.get("wifi") or {}).get("mac"): d["id"] for d in devices}
        for row in waiting.rows():
            remember_colour(settings, row["mac"], colour_from_serial(row["serial"]))
        # Whether the button of a frame that is here can add it now.
        asks = any(add_by_button.may_ask(settings, device) for device in devices)
        by_button = {mac for mac, _ in waiting.new()} if asks else set()
        wifi = [
            {
                "address": "wifi:" + row["mac"],
                "name": frame_name(settings, row["mac"]),
                "kind": "wifi",
                "identity": {
                    "kind": "wifi",
                    "sw_version": row["version"],
                    "serial": row["serial"],
                    "case_color": frame_colour(settings, row["mac"]),
                    "suggested_name": frame_name(settings, row["mac"]),
                },
                "already_added": row["mac"] in by_mac,
                "device_id": by_mac.get(row["mac"]),
                "by_button": row["mac"] in by_button and row["mac"] not in by_mac,
            }
            for row in waiting.rows()
        ]
        if not settings.is_ha_app:
            return wifi
        # After its setup a frame calls over Wi-Fi while Home Assistant still remembers its Bluetooth.
        calling = {row["mac"] for row in waiting.rows() if row["ago"] < 120}
        try:
            rows = (await c6_service("nearby", {})).get("screens", [])
        except HTTPException:
            if wifi:
                return wifi  # Bluetooth trouble does not hide a frame on Wi-Fi
            raise
        linked = {d.get("ble_address") for d in devices}
        visits = {(d.get("wifi") or {}).get("mac"): d.get("last_seen") for d in devices}

        def carried_on(row) -> bool:
            """A frame that came by over Wi-Fi after its last advertisement is no longer being set up."""
            visit, ago = visits.get(row["address"]), row.get("ago")
            if not visit or not isinstance(ago, (int, float)):
                return False
            return (datetime.now(timezone.utc) - datetime.fromisoformat(visit)).total_seconds() < ago

        found, setting_up = [], set()
        for row in rows:
            if row.get("kind") != "simulator":
                row = {**row, "name": frame_name(settings, row["address"])}
            if row.get("kind") != "studio":
                found.append({**row, "already_added": row["address"] in linked})
            elif row["address"] not in calling and not carried_on(row):
                setting_up.add(row["address"])
                added = by_mac.get(row["address"])
                found.append({**row, "already_added": added is not None, "device_id": added})
        return [r for r in wifi if r["address"].removeprefix("wifi:") not in setting_up] + found

    @router.post("/api/devices/discovered/{address}/wifi")
    async def connect_to_wifi(address: str, payload: dict = Body(...)) -> dict:
        """Set up a frame with our firmware: with only the code it lists the networks, with the rest it joins one.

        The password only passes through. It is not kept or logged here, in Home Assistant or in an error.
        """
        fields = {"code", "ssid", "password", "server"}
        if set(payload) - fields or not all(isinstance(v, str) for v in payload.values()):
            raise HTTPException(422, "Incomplete request")
        try:
            result = await ha_client._ha_api_post(
                settings, "eink_studio/frame_setup", {**payload, "address": address}, timeout=250
            )
        except HTTPException as err:
            if err.status_code == 404:
                raise HTTPException(502, "Restart Home Assistant once to load the new integration") from err
            raise
        if not isinstance(result, dict):
            raise HTTPException(502, "Home Assistant gave no answer")
        if result.get("connected"):
            # Whoever typed the code stood in front of the frame, so it may have a new key.
            mac = wifi_frames.valid_mac(address)
            for device in get_devices(settings):
                if mac and (device.get("wifi") or {}).get("mac") == mac:
                    wifi_frames.allow_again(settings, device["id"])
        return result

    @router.post("/api/devices/discovered/{address}/identify")
    async def identify_nearby(address: str):
        identity = await contact_frame(address)
        serial = (identity.get("device_info") or {}).get("serial") or identity.get("serial")
        identity["case_color"] = colour_from_serial(serial) or identity.get("case_color")
        identity["suggested_name"] = None
        if identity.get("kind") == "frame":
            remember_colour(settings, address, identity["case_color"])
            identity["suggested_name"] = frame_name(settings, address)
        identities[address] = (time.monotonic(), identity)
        return identity

    def _identify_frame(number, colour) -> tuple[bytes, bytes]:
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 99:
            raise HTTPException(422, "Choose a number from 1 to 99")
        if colour is not None and colour not in ("black", "white", "blue", "red"):
            raise HTTPException(422, "Choose a case colour")
        result = render_flat(identify_image(number, colour).tobytes())
        png = io.BytesIO()
        result.preview_image().save(png, format="PNG")
        return result.frame, png.getvalue()

    @router.get("/api/identify-image")
    async def identify_preview(number: int = 1, colour: str | None = None) -> Response:
        """The identify image as the panel would show it (PNG)."""
        return Response(_identify_frame(number, colour or None)[1], media_type="image/png")

    @router.post("/api/devices/discovered/{address}/identify-image")
    async def identify_nearby_image(address: str, payload: dict = Body(...)) -> dict:
        """Show the identify image on a frame that is not added yet (replaces what it shows)."""
        frame, _ = _identify_frame(payload.get("number", 1), payload.get("colour"))
        if not any(r["address"] == address for r in await discovered_screens()):
            raise HTTPException(422, "This frame is no longer nearby")
        return await contact_frame(address, frame)

    @router.post("/api/devices/{device_id}/identify")
    async def identify_screen(device_id: str) -> dict:
        """Identify an added screen. A frame gets the identify image; a simulator only shows it in the app."""
        device = get_device(settings, device_id)
        number = next((i + 1 for i, d in enumerate(get_devices(settings)) if d["id"] == device_id), 1)
        frame, _ = _identify_frame(number, device.get("case_color"))
        if wifi_frames.is_wifi_frame(device):
            update_device(settings, device_id, {"identify": [number, device.get("case_color")]})
            return {"number": number, "colour": device.get("case_color"), "sent": False, "queued": True}
        if device.get("ble_address"):
            await send_to_device(device, frame)
            update_device(settings, device_id, {"sent_state": None})  # its own content is off the panel
            on_panel.sent(settings, device_id, frame, turned=False, after_report=True)
            count_delivery(settings, device_id, None)
        return {"number": number, "colour": device.get("case_color"), "sent": bool(device.get("ble_address"))}

    @router.post("/api/devices/{device_id}/send-frame")
    async def send_c6_frame(device_id: str):
        device = get_device(settings, device_id)
        if not device.get("ble_address"):
            raise HTTPException(422, "Choose a linked frame")
        path = device_image_path(settings, device_id, "frame.bin")
        shown = get_device_state(settings, device_id).get("updated_at")
        if path.is_file():
            frame = path.read_bytes()
        else:
            start = start_screen(settings, device)
            if start is None:
                raise HTTPException(409, "Choose content for this screen first")
            frame = start.frame
        result = await send_to_device(device, frame)
        update_device(settings, device_id, {"sent_state": shown})
        on_panel.sent(settings, device_id, frame, turned=False, after_report=True)
        count_delivery(settings, device_id, shown)
        return result

    @router.post("/api/devices", status_code=201)
    async def add_device(payload: dict = Body(...)) -> dict:
        """Add a development simulator representing another PicPak screen."""
        kind = payload.get("kind", "simulator")
        if kind not in ("simulator", "c6", "wifi"):
            raise HTTPException(422, "Choose a simulated screen")
        assignment = payload.get("assignment")
        design = None
        if assignment is not None:
            if not isinstance(assignment, dict):
                raise HTTPException(422, "Choose first content")
            if assignment.get("type") == "playlist":
                playlist = next(
                    (p for p in list_playlists(settings) if p["id"] == assignment.get("playlist_id")), None
                )
                if not playlist or not playlist.get("design_ids"):
                    raise HTTPException(422, "Choose a playlist with content")
                first_id = playlist["design_ids"][0]
            elif assignment.get("type") == "item" and isinstance(assignment.get("item_id"), str):
                first_id = assignment["item_id"]
            else:
                raise HTTPException(422, "Choose an item or playlist")
            design = _read_design(_design_path(settings, first_id))
        address = None
        if kind == "c6":
            address = payload.get("discovery_token")
            if not isinstance(address, str) or not any(
                r["address"] == address for r in await discovered_screens()
            ):
                raise HTTPException(422, "This frame is no longer nearby")
            if any(d.get("ble_address") == address for d in get_devices(settings)):
                raise HTTPException(409, "Screen already added")
            # The dialog has just read this frame; a second connection only costs time and battery.
            read_at, identity = identities.get(address, (0.0, None))
            if identity is None or time.monotonic() - read_at > 600:
                identity = await identify_nearby(address)
            if identity.get("hw_version") != "C6-SIM" and identity.get("kind") != "frame":
                raise HTTPException(422, "Unexpected board identity")
        mac = seen = None
        if kind == "wifi":
            mac = wifi_frames.valid_mac(str(payload.get("discovery_token", "")).removeprefix("wifi:"))
            if mac and any((d.get("wifi") or {}).get("mac") == mac for d in get_devices(settings)):
                raise HTTPException(409, "Screen already added")
            seen = waiting.get(mac) if mac else None
            if seen is None:
                raise HTTPException(
                    422, "This frame has not called for a while. Press its button and try again."
                )
        area = payload.get("area_id")
        if area is not None and (not isinstance(area, str) or len(area) > 100):
            raise HTTPException(422, "Invalid area")
        panel = payload.get("panel", "picpak_42") if kind == "simulator" else "picpak_42"
        screen = create_simulated_device(
            settings,
            payload.get("name"),
            payload.get("case_color", "black"),
            panel,
            payload.get("orientation", "landscape"),
        )
        if area:
            screen = update_device(settings, screen["id"], {"area_id": area})
        if mac or (address and identity.get("kind") == "frame"):
            remember_colour(settings, mac or address, payload.get("case_color"))  # not the default
        if address:
            update_device(
                settings,
                screen["id"],
                {
                    "ble_address": address,
                    "battery_percent": identity.get("battery_percent"),
                    "firmware": {
                        "mode": "stock" if identity.get("kind") == "frame" else "c6",
                        "version": identity.get("sw_version"),
                    },
                    "serial": (identity.get("device_info") or {}).get("serial") or identity.get("serial"),
                    "hardware": identity.get("hw_version"),
                    "device_info": identity.get("device_info") or {},
                },
            )
        if seen:
            update_device(
                settings,
                screen["id"],
                {
                    "wifi": {"mac": mac, "id": wifi_frames.link(settings, screen["id"], mac, seen["id"])},
                    "firmware": {"mode": wifi_frames.MODE, "version": seen["version"]},
                    "serial": seen["serial"],
                    "settings": {**screen["settings"], "connection": "ble_wifi"},
                },
            )
        if assignment:
            try:
                await assign_screens({"device_ids": [screen["id"]], "assignment": assignment})
                if assignment["type"] == "playlist":
                    display_item(settings, screen["id"], design)
            except Exception:
                _detach_devices_from_playlists(settings, [screen["id"]])
                wifi_frames.unlink(settings, screen["id"])
                remove_device(settings, screen["id"])
                raise
        if seen:
            waiting.drop(mac)  # listed again only when it asks for a key it can no longer get
        return get_device(settings, screen["id"])

    async def add_next_to(device: dict, mac: str) -> None:
        """Add this waiting frame as Add screen does, with what the app knows about it. What it shows is chosen
        later, so it starts with the code that leads there."""
        remember_colour(settings, mac, colour_from_serial((waiting.get(mac) or {}).get("serial")))
        colour = frame_colour(settings, mac)
        wanted = {"kind": "wifi", "discovery_token": "wifi:" + mac, "name": frame_name(settings, mac)}
        screen = await add_device({**wanted, **({"case_color": colour} if colour else {})})
        update_device(settings, screen["id"], {"added_with": device["id"]})

    @router.delete("/api/devices/{device_id}/group-offer", status_code=204)
    async def decline_group(device_id: str) -> Response:
        """The app offers to group a frame with the one whose button added it. Not wanted: do not ask again."""
        update_device(settings, device_id, {"added_with": None})
        return Response(status_code=204)

    undo_entries = {}

    @router.post("/api/devices/assign")
    async def assign_request(payload: dict = Body(...)) -> dict:
        if payload.get("offer_undo") is not True:
            return await assign_screens(payload)
        devices = await list_devices()
        targets = payload.get("device_ids")
        if not isinstance(targets, list):
            raise HTTPException(422, "Choose screens")
        before = [d for d in devices if d["id"] in targets]
        result = await assign_screens(payload)
        now = time.monotonic()
        for key, (expires, previous) in list(undo_entries.items()):
            if expires <= now or any(d["id"] in targets for d in previous):
                del undo_entries[key]
        token = uuid.uuid4().hex
        undo_entries[token] = (now + 12, before)
        return {**result, "undo": token}

    @router.post("/api/devices/assign/undo/{token}")
    async def undo_assignment(token: str):
        entry = undo_entries.pop(token, None)
        if entry is None or time.monotonic() > entry[0]:
            raise HTTPException(409, "The undo period has ended")
        for device in entry[1]:
            id_ = device["id"]
            override = device["override"]
            assignment = override["assignment"] if override else device["assignment"]
            await assign_screens({"device_ids": [id_], "assignment": assignment}, restore=True)
            if device.get("playback") and assignment and assignment.get("playlist_id"):
                playlist = next(p for p in list_playlists(settings) if p["id"] == assignment["playlist_id"])
                if len(go_along(id_)) == 1:  # or it is where the others of its group are by now
                    jump(id_, playlist, min(device["playback"]["index"], len(playlist["design_ids"]) - 1))
                update_device(settings, id_, {"paused": bool(device.get("paused"))})
            shown = device["current_item"]
            if shown:
                design = _read_design(_design_path(settings, shown["id"]))
                display_item(
                    settings,
                    id_,
                    design,
                    assignment=device["assignment"],
                    slice_info=groups.share(device["assignment"], design),
                )
            else:
                clear_display(settings, id_)
            if override:
                path = settings.data_dir / "rule-runtime.json"
                runtime = _read_json(path, {})
                runtime.setdefault("overrides", {})[id_] = override
                _write_schedule(path, runtime)
        return {"ok": True}

    async def assign_screens(payload: dict, restore=False) -> dict:
        device_ids = payload.get("device_ids")
        assignment = payload.get("assignment")
        if (
            not isinstance(device_ids, list)
            or not device_ids
            or any(not isinstance(value, str) for value in device_ids)
        ):
            raise HTTPException(422, "Choose one or more screens")
        if len(set(device_ids)) != len(device_ids):
            raise HTTPException(422, "Choose each screen only once")
        for device_id in device_ids:
            get_device(settings, device_id)
        if assignment is not None:
            if not isinstance(assignment, dict) or assignment.get("type") not in {"item", "playlist"}:
                raise HTTPException(422, "Choose an item or playlist assignment")
            if assignment["type"] == "item":
                item_id = assignment.get("item_id")
                if not isinstance(item_id, str):
                    raise HTTPException(422, "An item assignment needs an item ID")
                design = _read_design(_design_path(settings, item_id))
                split = assignment.get("slice")
                if split is not None and (
                    not isinstance(split, dict)
                    or isinstance(split.get("count"), bool)
                    or split.get("count") not in {2, 3, 4}
                    or (
                        restore
                        and (
                            len(device_ids) != 1
                            or type(split.get("index")) is not int
                            or not 0 <= split["index"] < split["count"]
                        )
                    )
                    or (
                        len(device_ids) != split.get("count")
                        and not (
                            restore
                            and len(device_ids) == 1
                            and type(split.get("index")) is int
                            and 0 <= split["index"] < split["count"]
                        )
                    )
                    or len(set(device_ids)) != len(device_ids)
                ):
                    raise HTTPException(422, "Choose 2–4 unique screens, one for each image slice")
                # A group knows its own order and the space between its frames.
                group = groups.group_with(settings, device_ids) if split and not restore else None
                device_ids = group["device_ids"] if group else device_ids
                _detach_devices_from_playlists(settings, device_ids)
                set_assignments(settings, device_ids, assignment)
                devices = [get_device(settings, device_id) for device_id in device_ids]
                for position, device in enumerate(devices):
                    slice_info = None
                    if split and restore:
                        slice_info = split
                    elif split:
                        slice_info = {"index": position, "count": len(devices)}
                        slice_info = groups.part(group, device["id"]) if group else slice_info
                    display_item(
                        settings,
                        device["id"],
                        design,
                        assignment={"type": "item", "item_id": item_id, "slice": slice_info},
                        slice_info=slice_info,
                    )
                forget_overrides(device_ids)
                return {"devices": get_devices(settings)}
            playlist_id = assignment.get("playlist_id")
            playlists = list_playlists(settings)
            playlist = next((item for item in playlists if item.get("id") == playlist_id), None)
            if playlist is None:
                raise HTTPException(404, "Playlist not found")
            if not playlist["design_ids"]:
                raise HTTPException(422, "Choose a playlist with content")
            split, parts = assignment.get("slice"), {}
            if split is not None:
                group = groups.group_of(settings, device_ids[0])
                if restore and len(device_ids) == 1:
                    parts = {device_ids[0]: split}
                elif group and set(device_ids) <= set(group["device_ids"]):
                    parts = {id_: groups.part(group, id_) for id_ in device_ids}
                else:
                    raise HTTPException(422, "Make a group of these screens to play it on them together")
            playlists = _detach_devices_from_playlists(settings, device_ids, keep_playlist=playlist_id)
            playlist = next(item for item in playlists if item.get("id") == playlist_id)
            set_assignments(settings, device_ids, assignment)
            for id_, mine in parts.items():
                set_assignment(settings, id_, {**assignment, "slice": mine})
            playlist["target_device_ids"] = sorted(
                set(playlist.get("target_device_ids", [])) | set(device_ids)
            )
            _write_schedule(settings.data_dir / "playlists.json", playlists)
            forget_overrides(device_ids)
            if parts and not restore:
                for id_ in device_ids:  # one that was paused before would hold up the others
                    update_device(settings, id_, {"paused": False})
            for ids in [device_ids] if parts else [[id_] for id_ in device_ids]:
                start(ids, playlist)
        else:
            _detach_devices_from_playlists(settings, device_ids)
            set_assignments(settings, device_ids, None)
        forget_overrides(device_ids)
        return {"devices": get_devices(settings)}

    def forget_overrides(ids):
        path = settings.data_dir / "rule-runtime.json"
        runtime = _read_json(path, {})
        overrides = runtime.get("overrides", {})
        if no_longer_waiting(runtime, ids) or any(id_ in overrides for id_ in ids):
            for id_ in ids:
                overrides.pop(id_, None)
            _write_schedule(path, runtime)

    @router.patch("/api/devices/{device_id}")
    async def rename_device(device_id: str, payload: dict = Body(...)) -> dict:
        if not payload or set(payload) - {"name", "area_id"}:
            raise HTTPException(422, "Choose a screen name or area")
        if "name" in payload:
            name = payload["name"]
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
                raise HTTPException(422, "Enter a screen name of up to 60 characters")
            payload["name"] = name.strip()
        area = payload.get("area_id")
        if area is not None and (not isinstance(area, str) or len(area) > 100):
            raise HTTPException(422, "Invalid area")
        before = get_device(settings, device_id)
        screen = update_device(settings, device_id, payload)
        if "name" in payload and payload["name"] != before["name"]:
            activity.record(settings, device_id, "renamed", name=payload["name"])
        return screen

    @router.get("/api/devices/{device_id}/activity")
    async def screen_activity(device_id: str) -> list:
        """What happened on this screen, newest first."""
        get_device(settings, device_id)
        return list(reversed(activity.read(settings, device_id)))

    @router.get("/api/devices/{device_id}/battery")
    async def screen_battery(device_id: str) -> list:
        """What the frame measured at its visits, oldest first."""
        get_device(settings, device_id)
        return battery_log.read(settings, device_id)

    @router.put("/api/devices/order")
    async def order_screens(payload: list = Body(...)) -> list:
        reorder_devices(settings, payload)
        return await list_devices()

    async def validate_mapping(mapping: dict) -> None:
        if not isinstance(mapping, dict) or set(mapping) != {"single", "double", "long"}:
            raise HTTPException(422, "Choose actions for single, double and long press")
        for choice in mapping.values():
            if not isinstance(choice, dict):
                raise HTTPException(422, "Invalid button action")
            action = choice.get("action")
            allowed = (
                "next_item",
                "previous_item",
                "show_item",
                "switch_playlist",
                "toggle_pause",
                "show_status",
                "refresh_now",
                "none",
                "send_to_ha",
                "run_script",
            )
            if action not in allowed or (action in ("send_to_ha", "run_script") and not settings.is_ha_app):
                raise HTTPException(422, "Choose an available button action")
            parameter = {
                "show_item": "item_id",
                "switch_playlist": "playlist_id",
                "run_script": "entity_id",
            }.get(action)
            if set(choice) != ({"action", parameter} if parameter else {"action"}):
                raise HTTPException(422, "Choose a target for this action")
            if parameter and not isinstance(choice[parameter], str):
                raise HTTPException(422, "Invalid action target")
            if action == "show_item":
                _read_design(_design_path(settings, choice[parameter]))
            elif action == "switch_playlist" and not any(
                p["id"] == choice[parameter] for p in list_playlists(settings)
            ):
                raise HTTPException(422, "Playlist not found")
            elif action == "run_script":
                if not re.fullmatch(r"script\.[a-z0-9_]+", choice[parameter]):
                    raise HTTPException(422, "Choose a Home Assistant script")
                await ha_client._ha_api_get(settings, "states/" + choice[parameter])

    @router.put("/api/settings/app-address")
    async def set_app_address(payload: dict = Body(...)) -> dict:
        """Where a phone finds the app: the QR code on a screen without content leads there."""
        try:
            return {"url": save_app_address(settings, payload.get("url"))}
        except ValueError as err:
            raise HTTPException(422, str(err)) from err

    @router.get("/api/settings/frame-network")
    async def get_frame_network() -> dict:
        """The network the frames should know for later, and which of them have it. Never the password."""
        return frame_network.overview(settings)

    @router.put("/api/settings/frame-network")
    async def set_frame_network(payload: dict = Body(...)) -> dict:
        try:
            frame_network.save(settings, payload.get("ssid"), payload.get("password"))
        except ValueError as err:
            raise HTTPException(422, str(err)) from err
        return frame_network.overview(settings)

    @router.delete("/api/settings/frame-network", status_code=204)
    async def forget_frame_network():
        """Stop handing it out. A frame that has it keeps it."""
        frame_network.forget(settings)
        return Response(status_code=204)

    @router.get("/api/settings/colours")
    async def get_photo_style() -> dict:
        """The photo style new photos start with. Each photo has its own, chosen in its editor."""
        return {"style": default_colour_style(settings)}

    @router.get("/api/settings/colours/compare/{style}")
    async def photo_compare(style: str, item: str | None = None, shape: str = "landscape") -> Response:
        """An item as the panel shows it in this style: item `item`, else the newest photo (or a sample)."""
        if shape not in ORIENTATIONS:
            raise HTTPException(422, "Choose landscape or portrait")
        if style not in COLOUR_STYLES:
            raise HTTPException(404, "Unknown photo style")
        if item is not None and not re.fullmatch(r"[0-9a-f]{32}", item):
            raise HTTPException(404, "Item not found")
        try:
            png = await asyncio.to_thread(photo_style_compare, settings, style, item, shape)
        except FileNotFoundError as err:
            raise HTTPException(404, "Item not found") from err
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.put("/api/settings/colours")
    async def set_photo_style(payload: dict = Body(...)) -> dict:
        """Choose the photo style new photos start with; photos you already have keep theirs."""
        style = payload.get("style")
        if style not in COLOUR_STYLES:
            raise HTTPException(422, UNKNOWN_STYLE)
        save_default_colour_style(settings, style)
        return {"style": style}

    @router.get("/api/settings/language")
    async def get_language() -> dict:
        """The language of the words that items add by themselves."""
        return {"screens": words.saved_language(settings), "languages": words.LANGUAGES}

    @router.put("/api/settings/language")
    def set_language(payload: dict = Body(...)) -> dict:
        try:
            words.save_language(settings, payload.get("screens"))
        except (TypeError, ValueError) as err:
            raise HTTPException(422, "Choose one of the languages") from err
        redraw_worded_items(settings)
        return {"screens": words.saved_language(settings)}

    @router.get("/api/settings/new-screens")
    async def new_screen_defaults() -> dict:
        return default_preferences(settings)

    @router.put("/api/settings/new-screens")
    async def save_new_screen_defaults(payload: dict = Body(...)) -> dict:
        if (
            set(payload) != {"button", "checkin_minutes", "connection"}
            or type(payload["checkin_minutes"]) is not int
            or payload["checkin_minutes"] not in CHECKIN_MINUTES
            or payload["connection"] not in ("ble", "ble_wifi")
        ):
            raise HTTPException(422, "Invalid defaults for new screens")
        await validate_mapping(payload["button"])
        _write_schedule(settings.data_dir / "new-screens.json", payload)
        return payload

    @router.put("/api/devices/{device_id}/settings")
    async def save_screen_settings(device_id: str, payload: dict = Body(...)) -> dict:
        await validate_mapping(payload.get("button"))
        before = get_device(settings, device_id)["settings"].get("orientation")
        screen = update_settings(settings, device_id, payload)
        photo16.prepare(
            settings, screen
        )  # when it was just turned on, so the image is there at the next visit
        if screen["settings"].get("orientation") != before:
            # Turned the other way: show what was on it again, laid out for the new shape.
            state = get_device_state(settings, device_id)
            current = state.get("current_item") or {}
            try:
                design = _read_design(_design_path(settings, current["id"])) if current.get("id") else None
            except HTTPException:
                design = None
            if design is not None:
                display_item(
                    settings,
                    device_id,
                    design,
                    slice_info=state.get("slice"),
                    via={"turned": screen["settings"]["orientation"]},
                    redraw=True,
                )
        return screen

    @router.post("/api/devices/{device_id}/refresh")
    async def refresh_screen(device_id: str) -> dict:
        if wifi_frames.is_wifi_frame(get_device(settings, device_id)):
            raise HTTPException(
                409, "This frame is asleep until its next check-in. Tap its button to wake it now."
            )
        return checkin(settings, device_id)

    @router.post("/api/devices/{device_id}/reconnect")
    async def reconnect_frame(device_id: str) -> dict:
        """Give a Wi-Fi frame that lost its key a new one at its next call."""
        if not wifi_frames.allow_again(settings, get_device(settings, device_id)["id"]):
            raise HTTPException(422, "This screen is not a frame on Wi-Fi")
        return {"ok": True}

    @router.post("/api/devices/{device_id}/press")
    async def press_button(device_id: str, payload: dict = Body(...)) -> dict:
        press = payload.get("press")
        if set(payload) - {"press", "try_action"} or press not in ("single", "double", "long"):
            raise HTTPException(422, "Choose single, double or long press")
        device = get_device(settings, device_id)
        choice = device["settings"]["button"][press]
        if "try_action" in payload:
            choice = payload["try_action"]
            await validate_mapping({**device["settings"]["button"], press: choice})
        if not wifi_frames.is_wifi_frame(device):  # those report their own check-ins
            checkin(settings, device_id)
        action = choice["action"]
        if "try_action" not in payload and pairing.takes(device_id):
            # Someone is making a group in the app: this press only says which frame is next.
            activity.record(settings, device_id, "press", press=press, action="pair")
            at = datetime.now(timezone.utc).isoformat()
            return {"screen_id": device_id, "press": press, "action": "pair", "pressed_at": at}
        # A message that waits for someone: this press says that it was seen, and does nothing else.
        seen = message_on(settings, device) if press == "single" and "try_action" not in payload else None
        action = "dismiss" if seen else action
        if "try_action" not in payload:
            activity.record(settings, device_id, "press", press=press, action=action)
            insights.pressed(settings, device_id, press, action)
        now = datetime.now(timezone.utc)
        event = {"screen_id": device_id, "press": press, "action": action, "pressed_at": now.isoformat()}
        if seen:
            event["rule_id"] = seen
            dismiss(settings, seen)
        playlist_id = (device.get("assignment") or {}).get("playlist_id")
        along = go_along(device_id)
        if action == "switch_playlist":
            playlist_id = choice["playlist_id"]
            assignment = {"type": "playlist", "playlist_id": playlist_id}
            if len(along) > 1:
                assignment["slice"] = {"count": len(along)}
            await assign_screens({"device_ids": along, "assignment": assignment})
        if action in ("next_item", "previous_item", "switch_playlist"):
            playlist = next((p for p in list_playlists(settings) if p["id"] == playlist_id), {})
            items = playlist.get("design_ids", [])
            if items:
                place = place_of(device_id, playlist)
                if action == "switch_playlist":  # already started by assigning it
                    go_to([device_id], place, pressed=device_id, press=press)
                elif place and device.get("follows") == place["last_at"]:
                    # The others of its group are there already, and so is this one after this visit.
                    update_device(settings, device_id, {"follows": None})
                else:
                    shown = (get_device_state(settings, device_id).get("current_item") or {}).get("id")
                    following = playlist_turns.step(
                        playlist,
                        read_item,
                        place,
                        shown,
                        now.astimezone(),
                        back=action == "previous_item",
                    )
                    go_to(along, following, pressed=device_id, press=press)
        elif action == "show_item":
            await assign_screens(
                {"device_ids": [device_id], "assignment": {"type": "item", "item_id": choice["item_id"]}}
            )
        elif action == "toggle_pause":
            paused = any(get_device(settings, id_).get("paused") for id_ in along)
            for id_ in along:
                update_device(settings, id_, {"paused": not paused})
        elif action == "show_status":
            if wifi_frames.is_wifi_frame(device):  # on the panel itself, at this check-in or the next
                update_device(settings, device_id, {"status_asked": now.isoformat()})
            else:
                update_device(
                    settings, device_id, {"status_until": (now + timedelta(seconds=30)).isoformat()}
                )
        elif action == "refresh_now":
            await refresh_shown(settings, device_id)
        update_device(settings, device_id, {"last_press": event})
        if settings.is_ha_app:
            await ha_client._ha_api_post(settings, "events/eink_studio_press", event)
            if action == "run_script":
                await ha_client._ha_api_post(
                    settings, "services/script/turn_on", {"entity_id": choice["entity_id"]}
                )
        return event

    async def press_on_frame(device_id: str, press: str, panel: str | None, ask: bool) -> None:
        """A press that a frame tells of itself: for a group that is being made, for a question or a message on its
        panel, or else for what its button is set to."""
        if pairing.listening():
            questions.over(device_id, panel)
        else:
            device = get_device(settings, device_id)
            # Someone who takes a message away should not get a question instead.
            ask = ask and not updates.starts_now(device) and not message_on(settings, device)
            about = questions.pressed(device, press, panel, ask)
            if about:
                action, mac = about
                if action == "add_frame":
                    await add_next_to(device, mac)
                activity.record(settings, device_id, "press", press=press, action=action)
                return
        await press_button(device_id, {"press": press})

    @router.delete("/api/devices/{device_id}", status_code=204)
    async def remove_screen(device_id: str, clear: bool = False) -> Response:
        """Remove a screen. Keep the last image: gone at once. Clear the screen: the frame gets a blank
        image at its next check-in and is removed then; until that it can be cancelled."""
        device = get_device(settings, device_id)
        rules = list_rules(settings)
        touched = [rule["id"] for rule in rules if device_id in rule.get("target_device_ids", ["simulator"])]
        _detach_devices_from_playlists(settings, [device_id])
        for rule in rules:
            targets = rule.get("target_device_ids", ["simulator"])
            if device_id in targets:
                rule["target_device_ids"] = [key for key in targets if key != device_id]
                if not rule["target_device_ids"]:
                    rule["was_enabled"] = rule.get("enabled", True)
                    rule["enabled"] = False
        _write_schedule(settings.data_dir / "rules.json", rules)
        if not clear:
            wifi_frames.unlink(settings, device_id)
            remove_device(settings, device_id)
            together.settle(settings)  # the others of its group share the picture without it
            return Response(status_code=204)
        now = datetime.now(timezone.utc)
        update_device(
            settings,
            device_id,
            {
                "removing": {
                    "since": now.isoformat(),
                    "assignment": device.get("assignment"),
                    "rule_ids": touched,
                },
                "pending": [{"kind": "remove", "since": now.isoformat()}],
                "next_checkin": device.get("next_checkin")
                or (now + timedelta(minutes=device["settings"]["checkin_minutes"])).isoformat(),
            },
        )
        if device.get("ble_address"):
            # A linked frame that is in reach gets the blank image now; otherwise at its next check-in.
            try:
                blank = render_flat(bytes([255]) * (400 * 300 * 3)).frame
                await contact_frame(device["ble_address"], blank)
                checkin(settings, device_id)
            except HTTPException:
                pass
        return Response(status_code=204)

    @router.post("/api/devices/{device_id}/cancel-removal")
    async def cancel_removal(device_id: str) -> dict:
        """Keep a screen that is waiting to be cleared and removed, with its content and rules back."""
        device = get_device(settings, device_id)
        removing = device.get("removing")
        if not removing:
            raise HTTPException(409, "This screen is not being removed")
        rules = list_rules(settings)
        for rule in rules:
            if rule["id"] in removing.get("rule_ids", []):
                rule["target_device_ids"] = list(
                    dict.fromkeys([*rule.get("target_device_ids", []), device_id])
                )
                if "was_enabled" in rule:
                    rule["enabled"] = rule.pop("was_enabled")
        _write_schedule(settings.data_dir / "rules.json", rules)
        update_device(settings, device_id, {"removing": None, "pending": []})
        if removing.get("assignment"):
            await assign_screens(
                {"device_ids": [device_id], "assignment": removing["assignment"]}, restore=True
            )
            together.settle(settings)
        return get_device(settings, device_id)

    @router.get("/api/devices/{device_id}/preview")
    async def device_preview(device_id: str) -> Response:
        device = get_device(settings, device_id)
        in_16 = photo16.preview_path(settings, device)
        path = in_16 or device_image_path(settings, device_id, "preview.png")
        if not path.is_file():
            start = start_screen(settings, get_device(settings, device_id))
            if start is None:
                raise HTTPException(404, "This screen has no displayed item yet")
            return Response(panel_marks.on_preview(device, start.preview), media_type="image/png")
        if panel_marks.marks(device):
            return Response(panel_marks.on_preview(device, path.read_bytes()), media_type="image/png")
        return FileResponse(path, media_type="image/png")

    @router.get("/api/devices/{device_id}/panel-image")
    async def panel_image(device_id: str) -> Response:
        """What is on the panel of a frame (PNG), which can differ from what the screen should show."""
        device = get_device(settings, device_id)
        if not wifi_frames.is_wifi_frame(device) and not device.get("ble_address"):
            return await device_preview(device_id)  # a simulated panel has everything at once
        image = on_panel.picture(settings, device)
        if image is None:
            raise HTTPException(404, "The app does not know what is on this panel yet")
        return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/devices/{device_id}/frame")
    async def device_frame(device_id: str) -> Response:
        path = device_image_path(settings, device_id, "frame.bin")
        if not path.is_file():
            start = start_screen(settings, get_device(settings, device_id))
            if start is None:
                raise HTTPException(404, "This screen has no displayed item yet")
            return Response(start.frame, media_type="application/octet-stream")
        return FileResponse(path, media_type="application/octet-stream", filename=f"{device_id}-frame.bin")

    @router.post("/api/devices/{device_id}/show")
    async def show_on_device(device_id: str, payload: dict = Body(...)) -> dict:
        item_id = payload.get("item_id", payload.get("design_id"))
        if not isinstance(item_id, str):
            raise HTTPException(422, "item_id is required")
        design = _read_design(_design_path(settings, item_id))
        get_device(settings, device_id)
        # As when you choose it in the app: it takes the place of the playlist, also when that is saved later.
        _detach_devices_from_playlists(settings, [device_id])
        forget_overrides([device_id])
        return display_item(
            settings, device_id, design, assignment={"type": "item", "item_id": item_id, "slice": None}
        )

    @router.post("/api/devices/simulator/show")
    async def simulator_show(payload: dict = Body(...)) -> dict:
        """Show a previously rendered design on the simulator."""
        design_id = payload.get("design_id")
        if not isinstance(design_id, str):
            raise HTTPException(422, "design_id is required")
        design = _read_design(_design_path(settings, design_id))
        return _save_simulator_state(settings, design)

    @router.get("/api/devices/simulator/preview")
    async def simulator_preview() -> Response:
        """Return the image currently displayed by the simulator."""
        path = settings.data_dir / "simulator" / "preview.png"
        if not path.is_file():
            raise HTTPException(404, "The simulator is not displaying a design yet")
        return FileResponse(path, media_type="image/png")

    @router.get("/api/devices/simulator/frame")
    async def simulator_frame() -> Response:
        """Return the exact 30,000-byte framebuffer currently held by the simulator."""
        path = settings.data_dir / "simulator" / "frame.bin"
        if not path.is_file():
            raise HTTPException(404, "The simulator is not displaying a design yet")
        return FileResponse(path, media_type="application/octet-stream", filename="picpak-frame.bin")

    router.press_on_frame = press_on_frame  # for the server the frames talk to
    router.assign_screens = assign_screens
    return router
