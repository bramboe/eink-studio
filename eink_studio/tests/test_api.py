"""API-level smoke tests for template storage and the software simulator."""

from __future__ import annotations

import sys
from pathlib import Path
import tempfile
import unittest
from io import BytesIO
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio.config import Settings  # noqa: E402
from eink_studio.refresh import _refresh_dynamic_designs
from eink_studio.scheduler import _schedule_tick
from eink_studio.main import create_app  # noqa: E402


class BuilderApiTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.tempdir.name),
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    def test_case_colour_and_name_come_from_a_stock_serial(self):
        from eink_studio.devices import colour_from_serial, name_from_serial

        self.assertEqual(colour_from_serial("D2AB12N"), "black")
        self.assertEqual(colour_from_serial("d2ab12r"), "red")
        self.assertEqual(colour_from_serial("D6AB12W"), "white")
        self.assertEqual(name_from_serial("D6AB12W"), "PicPak AB12")
        self.assertIsNone(colour_from_serial("SN000000000000"))
        self.assertIsNone(colour_from_serial(None))
        self.assertEqual(name_from_serial("D2AB12B"), "PicPak AB12")
        self.assertIsNone(name_from_serial("C6SIM-0001"))

    def test_identify_image_and_simulator_identify(self):
        response = self.client.get("/api/identify-image?number=3&colour=blue")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Image.open(BytesIO(response.content)).size, (400, 300))
        self.assertEqual(self.client.get("/api/identify-image?number=0").status_code, 422)
        screen = self.client.post("/api/devices", json={"name": "Hall", "case_color": "red"}).json()
        result = self.client.post(f"/api/devices/{screen['id']}/identify").json()
        self.assertEqual(result["colour"], "red")
        self.assertFalse(result["sent"])  # a simulator only shows it in the app

    def test_new_screen_gets_its_area(self):
        screen = self.client.post("/api/devices", json={"name": "Hall", "area_id": "hallway"}).json()
        self.assertEqual(screen["area_id"], "hallway")

    def test_remove_with_clear_waits_for_the_screen_and_can_be_cancelled(self):
        item = self.client.post(
            "/api/designs/template", data={"name": "Note", "template_id": "text", "values": '{"text": "Hi"}'}
        ).json()
        screen = self.client.post(
            "/api/devices", json={"name": "Hall", "assignment": {"type": "item", "item_id": item["id"]}}
        ).json()
        self.assertEqual(self.client.delete(f"/api/devices/{screen['id']}?clear=true").status_code, 204)
        listed = {d["id"]: d for d in self.client.get("/api/devices").json()}
        self.assertTrue(listed[screen["id"]]["removing"])  # still there, waiting for its check-in
        self.assertEqual(listed[screen["id"]]["pending"][0]["kind"], "remove")
        kept = self.client.post(f"/api/devices/{screen['id']}/cancel-removal").json()
        self.assertFalse(kept.get("removing"))
        self.assertEqual(kept["assignment"]["item_id"], item["id"])  # content back
        self.client.delete(f"/api/devices/{screen['id']}?clear=true")
        self.client.post(f"/api/devices/{screen['id']}/refresh")  # the check-in clears and removes it
        self.assertNotIn(screen["id"], [d["id"] for d in self.client.get("/api/devices").json()])

    def test_a_photo_upload_without_the_file_explains_itself(self):
        for path in ("/api/designs", "/api/render/preview"):
            response = self.client.post(path, data={"name": "IMG_1234"})
            self.assertEqual(response.status_code, 400)
            self.assertIn("did not arrive", response.json()["detail"])

    def test_c6_discovery_requires_a_present_verified_board(self):
        address = "02:00:00:00:00:01"
        row = {"address": address, "name": "PICPAK-C6-SIM", "rssi": -51, "proxy": "test-proxy"}
        payload = {"name": "Test board", "kind": "c6", "discovery_token": address}
        self.assertEqual(self.client.get("/api/devices/discovered").json(), [])
        from dataclasses import replace

        config = replace(self.settings, supervisor_token="test")
        client = TestClient(create_app(config))
        with patch("eink_studio.ha_client._ha_api_post", new_callable=AsyncMock) as call:

            def response(_settings, service, _payload, **kwargs):
                return {
                    "service_response": {"screens": [row]}
                    if service.endswith("nearby")
                    else {"hw_version": "C6-SIM", "sw_version": "sim", "serial": "fixture"}
                }

            call.side_effect = response
            self.assertFalse(client.get("/api/devices/discovered").json()[0]["already_added"])
            result = client.post("/api/devices", json=payload)
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["ble_address"], address)
            self.assertTrue(client.get("/api/devices/discovered").json()[0]["already_added"])
            self.assertEqual(client.post("/api/devices", json=payload).status_code, 409)
            call.side_effect = None
            call.return_value = {"service_response": {"screens": []}}
            self.assertEqual(client.post("/api/devices", json=payload).status_code, 422)
        client.close()

    def test_manage_screen_order_remove_and_empty_inventory(self):
        ids = [row["id"] for row in self.client.get("/api/devices").json()]
        result = self.client.put("/api/devices/order", json=ids[::-1])
        self.assertEqual([row["id"] for row in result.json()], ids[::-1])
        self.assertEqual(self.client.put("/api/devices/order", json=ids[:1]).status_code, 422)
        self.assertEqual(
            self.client.patch("/api/devices/" + ids[0], json={"name": "Hall"}).json()["name"], "Hall"
        )
        for key in ids:
            self.assertEqual(self.client.delete("/api/devices/" + key).status_code, 204)
        self.assertEqual(self.client.get("/api/devices").json(), [])

    def test_new_defaults_apply_only_to_new_screens(self):
        path = "/api/settings/new-screens"
        defaults = self.client.get(path).json()
        defaults["button"]["single"] = {"action": "toggle_pause"}
        self.assertEqual(self.client.put(path, json=defaults).status_code, 200)
        screen = self.client.post("/api/devices", json={"name": "Hall"}).json()
        self.assertEqual(screen["settings"]["button"]["single"]["action"], "toggle_pause")
        self.assertEqual(
            self.client.get("/api/devices").json()[0]["settings"]["button"]["single"]["action"], "next_item"
        )
        defaults["button"]["setup"] = {"action": "none"}
        self.assertEqual(self.client.put(path, json=defaults).status_code, 422)

    def test_simulated_press_applies_pending_mapping_and_rejects_reserved_hold(self):
        root = "/api/devices/simulator"
        settings = self.client.get("/api/devices").json()[0]["settings"]
        settings["button"]["single"] = {"action": "toggle_pause"}
        updated = self.client.put(root + "/settings", json=settings).json()
        self.assertEqual(updated["pending"][0]["kind"], "settings")
        self.assertGreater(updated["settings"]["version"], updated["applied_settings_version"])
        self.assertEqual(self.client.put(root + "/settings", json=settings).status_code, 409)
        self.assertEqual(self.client.post(root + "/press", json={"press": "hold_10"}).status_code, 422)
        result = self.client.post(root + "/press", json={"press": "single"}).json()
        self.assertEqual(result["action"], "toggle_pause")
        after = self.client.get("/api/devices").json()[0]
        self.assertTrue(after["paused"])
        self.assertEqual(after["pending"], [])
        settings = after["settings"]
        for invalid in (
            {"action": "run_script", "entity_id": "script.example"},
            {"action": "unknown"},
            {"action": "show_item"},
            {"action": "none", "item_id": "unexpected"},
        ):
            settings["button"]["long"] = invalid
            self.assertEqual(self.client.put(root + "/settings", json=settings).status_code, 422)

    def test_templates_designs_and_simulator_round_trip(self):
        templates = self.client.get("/api/templates").json()
        self.assertEqual(
            {item["id"] for item in templates},
            {
                "photo",
                "photo_clock",
                "drawing",
                "weather_calendar",
                "notification",
                "energy",
                "text",
                "agenda",
                "weekly_menu",
                "reminders",
                "sensor",
                "weather",
                "combo",
            },
        )

        values = {"title": "Test notification", "message": "Connection restored."}
        preview = self.client.post(
            "/api/templates/notification/preview",
            data={"values": __import__("json").dumps(values)},
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.headers["content-type"], "image/png")

        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Testmelding",
                "template_id": "notification",
                "values": __import__("json").dumps(values),
            },
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        design = saved.json()
        self.assertEqual(design["frame_bytes"], 30000)

        frame = self.client.get(f"/api/designs/{design['id']}/frame")
        self.assertEqual(frame.status_code, 200)
        self.assertEqual(len(frame.content), 30000)

        shown = self.client.post("/api/devices/simulator/show", json={"design_id": design["id"]})
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual(shown.json()["current_design"]["id"], design["id"])
        state = self.client.get("/api/devices").json()[0]
        self.assertEqual(state["state"], "displaying")
        self.assertEqual(self.client.get("/api/devices/simulator/preview").status_code, 200)

        deleted = self.client.delete(f"/api/designs/{design['id']}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get(f"/api/designs/{design['id']}").status_code, 404)

    def test_notify_renders_and_displays_a_notification(self):
        response = self.client.post(
            "/api/notify", json={"title": "Door", "message": "Someone is at the front door"}
        )
        self.assertEqual(response.status_code, 201, response.text)
        design = response.json()["design"]
        self.assertEqual(design["template"], "notification")
        self.assertEqual(len(self.client.get("/api/devices/simulator/frame").content), 30000)

    def test_playlist_and_rule_validate_design_references(self):
        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Notitie",
                "template_id": "notification",
                "values": '{"title":"Test","message":"OK"}',
            },
        ).json()
        playlist = self.client.post(
            "/api/playlists",
            json={
                "name": "Dag",
                "design_ids": [saved["id"]],
                "interval_seconds": 60,
                "enabled": True,
            },
        )
        self.assertEqual(playlist.status_code, 201, playlist.text)
        bad = self.client.post(
            "/api/playlists",
            json={
                "name": "Invalid playlist",
                "design_ids": [{"bad": "id"}],
                "interval_seconds": 60,
            },
        )
        self.assertEqual(bad.status_code, 422)
        wrong_enabled = self.client.post(
            "/api/playlists",
            json={
                "name": "Invalid status",
                "design_ids": [saved["id"]],
                "interval_seconds": 60,
                "enabled": "false",
            },
        )
        self.assertEqual(wrong_enabled.status_code, 422)
        # Deleting an item takes it out of its playlists; a playlist left empty goes with it.
        self.assertEqual(self.client.delete(f"/api/designs/{saved['id']}").status_code, 204)
        self.assertNotIn(
            playlist.json()["id"], [item["id"] for item in self.client.get("/api/playlists").json()]
        )

    def test_multiple_playlists_targets_and_rule_test(self):
        item = self.client.post(
            "/api/designs/template",
            data={
                "name": "Rule card",
                "template_id": "notification",
                "values": '{"title":"Test","subtitle":"Temporary item"}',
            },
        ).json()
        devices = self.client.get("/api/devices").json()
        target_ids = [devices[1]["id"], devices[2]["id"]]
        for name in ("Kitchen loop", "Bedroom loop"):
            created = self.client.post(
                "/api/playlists",
                json={
                    "name": name,
                    "design_ids": [item["id"]],
                    "interval_seconds": 60,
                    "target_device_ids": target_ids[:1] if name.startswith("Kitchen") else target_ids[1:],
                },
            )
            self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(len(self.client.get("/api/playlists").json()), 2)
        self.assertEqual(
            [device["assignment"]["type"] for device in self.client.get("/api/devices").json()[1:3]],
            ["playlist", "playlist"],
        )

        rule = self.client.post(
            "/api/rules",
            json={
                "name": "Temporary screen",
                "design_id": item["id"],
                "trigger": {"type": "time", "at": "08:30"},
                "target_device_ids": [target_ids[0]],
                "duration": 120,
            },
        )
        self.assertEqual(rule.status_code, 201, rule.text)
        tested = self.client.post(f"/api/rules/{rule.json()['id']}/test")
        self.assertEqual(tested.status_code, 200, tested.text)
        state = self.client.get("/api/devices").json()
        kitchen = next(device for device in state if device["id"] == target_ids[0])
        self.assertEqual(kitchen["current_item"]["id"], item["id"])
        self.assertEqual(kitchen["assignment"]["type"], "item")

    def test_playlist_advances_in_sync_and_rule_restores_previous_assignment(self):
        item = self.client.post(
            "/api/designs/template",
            data={
                "name": "Loop item",
                "template_id": "notification",
                "values": '{"title":"Loop","subtitle":"Same on all screens"}',
            },
        ).json()
        devices = self.client.get("/api/devices").json()
        targets = [devices[1]["id"], devices[2]["id"]]
        playlist = self.client.post(
            "/api/playlists",
            json={
                "name": "Shared loop",
                "design_ids": [item["id"]],
                "interval_seconds": 3600,
                "target_device_ids": targets,
            },
        ).json()
        asyncio.run(_schedule_tick(self.settings))
        shown = self.client.get("/api/devices").json()
        self.assertEqual(
            [device["current_item"]["id"] for device in shown if device["id"] in targets],
            [item["id"], item["id"]],
        )

        rule = self.client.post(
            "/api/rules",
            json={
                "name": "Temporary override",
                "design_id": item["id"],
                "trigger": {"type": "time", "at": "08:30"},
                "target_device_ids": [targets[0]],
                "duration": 120,
            },
        ).json()
        self.client.post(f"/api/rules/{rule['id']}/test")
        runtime_path = self.settings.data_dir / "rule-runtime.json"
        runtime = __import__("json").loads(runtime_path.read_text())
        runtime["overrides"][targets[0]]["expires_at"] = "2000-01-01T00:00:00+00:00"
        runtime_path.write_text(__import__("json").dumps(runtime))
        asyncio.run(_schedule_tick(self.settings))
        restored = next(
            device for device in self.client.get("/api/devices").json() if device["id"] == targets[0]
        )
        self.assertEqual(restored["assignment"], {"type": "playlist", "playlist_id": playlist["id"]})

    def test_independent_playback_and_manual_override(self):
        items = [
            self.client.post(
                "/api/designs/template", data={"name": name, "template_id": "text", "values": "{}"}
            ).json()["id"]
            for name in ("One", "Two")
        ]
        screens = [d["id"] for d in self.client.get("/api/devices").json()[:2]]
        playlist = self.client.post("/api/playlists", json={"name": "Shared", "design_ids": items}).json()
        response = self.client.post(
            "/api/devices/assign",
            json={"device_ids": screens, "assignment": {"type": "playlist", "playlist_id": playlist["id"]}},
        )
        self.assertEqual(response.status_code, 200)
        endpoint = "/api/devices/" + screens[0] + "/playback"
        self.assertEqual(self.client.post(endpoint, json={"action": "jump", "index": 1}).status_code, 200)
        listed = self.client.get("/api/devices").json()
        self.assertEqual([d["playback"]["index"] for d in listed[:2]], [1, 0])
        self.assertTrue(listed[0]["playback"]["next_at"])
        self.assertEqual(
            self.client.post(
                endpoint, json={"action": "temporary", "item_id": items[0], "duration": "manual"}
            ).status_code,
            200,
        )
        self.assertEqual(self.client.get("/api/devices").json()[0]["override"]["rule_id"], "manual")
        self.assertEqual(self.client.post(endpoint, json={"action": "return"}).status_code, 200)
        screen = self.client.get("/api/devices").json()[0]
        self.assertEqual(screen["current_item"]["id"], items[1])
        self.assertIsNone(screen["override"])

    def test_photo_split_preview_and_assignment(self):
        image = BytesIO()
        Image.new("RGB", (800, 300), (200, 30, 50)).save(image, format="PNG")
        saved = self.client.post(
            "/api/designs",
            data={
                "name": "Wide",
            },
            files={"file": ("wide.png", image.getvalue(), "image/png")},
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        item = saved.json()
        split_previews = [
            self.client.get(f"/api/designs/{item['id']}/preview-slice?index={i}&count=2") for i in range(2)
        ]
        self.assertTrue(all(response.status_code == 200 for response in split_previews))
        targets = [device["id"] for device in self.client.get("/api/devices").json()[:2]]
        assigned = self.client.post(
            "/api/devices/assign",
            json={
                "device_ids": targets,
                "assignment": {"type": "item", "item_id": item["id"], "slice": {"count": 2}},
            },
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)
        self.assertEqual(
            [device["assignment"]["slice"]["index"] for device in assigned.json()["devices"][:2]], [0, 1]
        )

    def test_local_folder_import_creates_designs(self):
        image = BytesIO()
        Image.new("RGB", (40, 30), (220, 120, 60)).save(image, format="PNG")
        response = self.client.post(
            "/api/designs/import-folder",
            files=[("files", ("trip/photo.png", image.getvalue(), "image/png"))],
        )
        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        self.assertEqual(len(payload["imported"]), 1)
        self.assertEqual(payload["imported"][0]["name"], "photo")

    def test_ha_source_routes_validate_configuration(self):
        self.assertEqual(self.client.get("/api/home-assistant/entities?domain=unsupported").status_code, 422)
        self.assertEqual(self.client.get("/api/home-assistant/entities").status_code, 409)
        self.assertEqual(
            self.client.get("/api/home-assistant/calendars/calendar.bad-name/events").status_code,
            422,
        )

    def test_immich_connect_and_import_without_exposing_api_key(self):
        image = BytesIO()
        Image.new("RGB", (32, 24), (20, 160, 70)).save(image, format="JPEG")
        search_result = {
            "assets": {
                "items": [
                    {
                        "id": "12345678-1234-1234-1234-123456789abc",
                        "originalFileName": "garden.jpg",
                        "type": "IMAGE",
                    }
                ]
            }
        }
        with patch("eink_studio.routes.sources.immich_request", return_value=search_result):
            connected = self.client.post(
                "/api/sources/immich/connect",
                json={
                    "url": "http://immich.local:2283",
                    "api_key": "private-secret",
                },
            )
        self.assertEqual(connected.status_code, 200, connected.text)
        self.assertNotIn("private-secret", connected.text)
        with patch("eink_studio.routes.sources.immich_request", return_value=search_result):
            assets = self.client.get("/api/sources/immich/assets")
        self.assertEqual(assets.status_code, 200, assets.text)
        self.assertEqual(assets.json()[0]["name"], "garden.jpg")

        asset_id = "12345678-1234-1234-1234-123456789abc"
        with patch(
            "eink_studio.routes.sources.immich_request", return_value=(image.getvalue(), "image/jpeg")
        ):
            imported = self.client.post(f"/api/designs/immich/{asset_id}")
        self.assertEqual(imported.status_code, 201, imported.text)
        self.assertEqual(imported.json()["template"], "photo")

    def test_ics_feed_connect_refresh_and_disconnect(self):
        tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
        payload = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            f"DTSTART:{tomorrow:%Y%m%dT%H%M%SZ}\r\n"
            "SUMMARY:Home\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        ).encode("ascii")
        with patch("eink_studio.routes.sources.fetch_ics", return_value=payload):
            connected = self.client.post(
                "/api/sources/ics/connect",
                json={
                    "url": "https://calendar.example/private.ics?token=secret",
                },
            )
        self.assertEqual(connected.status_code, 200, connected.text)
        self.assertNotIn("secret", connected.text)
        self.assertTrue(self.client.get("/api/sources/ics/status").json()["connected"])
        with patch("eink_studio.routes.sources.fetch_ics", return_value=payload):
            events = self.client.get("/api/sources/ics/events?days=3")
        self.assertEqual(events.status_code, 200, events.text)
        self.assertEqual(events.json()[0]["summary"], "Home")
        self.assertEqual(self.client.delete("/api/sources/ics").status_code, 204)

    def test_dynamic_design_refresh_uses_ics_and_updates_active_simulator(self):
        rejected = self.client.post(
            "/api/designs/template",
            data={
                "name": "Live calendar",
                "template_id": "weather_calendar",
                "values": '{"events":"Old item"}',
                "source_refresh": '{"enabled":true,"interval_minutes":15}',
            },
        )
        self.assertEqual(rejected.status_code, 422)

        payload = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261130T170000Z\r\nSUMMARY:Home\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        with patch("eink_studio.routes.sources.fetch_ics", return_value=payload):
            connected = self.client.post(
                "/api/sources/ics/connect", json={"url": "https://calendar.example/feed.ics"}
            )
        self.assertEqual(connected.status_code, 200, connected.text)
        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Live calendar",
                "template_id": "weather_calendar",
                "values": '{"location":"Home","temperature":"18 C","condition":"Sunny","events":"Old item"}',
                "source_refresh": '{"enabled":true,"interval_minutes":15,"ics":true}',
            },
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        design = saved.json()
        self.client.post("/api/devices/simulator/show", json={"design_id": design["id"]})
        with patch("eink_studio.ha_client.fetch_ics", return_value=payload):
            asyncio.run(
                _refresh_dynamic_designs(self.settings, datetime(2026, 11, 30, 12, tzinfo=timezone.utc))
            )
        refreshed = self.client.get(f"/api/designs/{design['id']}").json()
        self.assertIn("Home", refreshed["template_values"]["events"])
        self.assertIsNotNone(refreshed["source_refresh_attempt_at"])
        self.assertEqual(self.client.get("/api/devices").json()[0]["current_design"]["id"], design["id"])

    def test_todo_refresh_updates_a_reminders_item(self):
        settings = Settings(
            data_dir=self.settings.data_dir,
            log_level="error",
            install_integration=False,
            supervisor_token="test-supervisor-token",
            ha_config_dir=None,
        )
        client = TestClient(create_app(settings))
        client.__enter__()
        try:
            saved = client.post(
                "/api/designs/template",
                data={
                    "name": "Shopping reminders",
                    "template_id": "reminders",
                    "values": '{"list":"Shopping","items":"Old item","show_max":"6"}',
                    "source_refresh": '{"enabled":true,"interval_minutes":15,"todo_entity":"todo.shopping_list"}',
                },
            )
            self.assertEqual(saved.status_code, 201, saved.text)
            result = {
                "service_response": {
                    "todo.shopping_list": {
                        "items": [
                            {"summary": "Milk", "status": "needs_action"},
                            {"summary": "Bread", "status": "needs_action"},
                        ]
                    }
                }
            }
            with patch("eink_studio.ha_client._ha_api_post", new=AsyncMock(return_value=result)) as get_items:
                asyncio.run(_refresh_dynamic_designs(settings, datetime.now(timezone.utc)))
            get_items.assert_awaited_once()
            refreshed = client.get(f"/api/designs/{saved.json()['id']}").json()
            self.assertEqual(refreshed["config"]["items"], "Milk\nBread")
        finally:
            client.__exit__(None, None, None)

    def test_battery_profile_and_estimate_api(self):
        self.assertIsNone(self.client.get("/api/power-profile").json()["profile"])
        profile = self.client.put(
            "/api/power-profile",
            json={
                "capacity_mah": 2500,
                "sleep_current_ma": 0.1,
                "refresh_charge_mah": 0.05,
                "reserve_percent": 20,
            },
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        estimate = self.client.get("/api/power-estimate?interval_minutes=30")
        self.assertEqual(estimate.status_code, 200, estimate.text)
        self.assertEqual(estimate.json()["estimate"]["average_current_ma"], 0.2)
        self.assertEqual(self.client.get("/api/power-estimate?interval_minutes=0").status_code, 422)
        self.assertEqual(
            self.client.put(
                "/api/power-profile",
                json={
                    "capacity_mah": 2500,
                    "sleep_current_ma": 0,
                    "refresh_charge_mah": 0,
                },
            ).status_code,
            422,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)


class IntegrationStatusTests(unittest.TestCase):
    def test_restart_notice_clears_once_bundled_version_calls_in(self):
        from types import SimpleNamespace

        from eink_studio.main import _integration_status, bundled_version

        updated = SimpleNamespace(status="updated")
        self.assertEqual(_integration_status(None, None), "pending")
        self.assertEqual(_integration_status(updated, None), "updated")
        self.assertEqual(_integration_status(updated, "0.0.1-old"), "updated")
        self.assertEqual(_integration_status(updated, bundled_version()), "active")
        self.assertEqual(_integration_status(SimpleNamespace(status="up_to_date"), None), "up_to_date")


class MoveImportTests(unittest.TestCase):
    def test_takes_over_moved_data_once(self):
        from eink_studio.move import MARKER, MOVE_DIR, import_moved_data

        with tempfile.TemporaryDirectory() as tmp:
            data, config = Path(tmp) / "data", Path(tmp) / "config"
            (config / MOVE_DIR / "designs").mkdir(parents=True)
            data.mkdir()
            (config / MOVE_DIR / "designs" / "a.json").write_text("{}")
            settings = Settings(
                data_dir=data,
                log_level="info",
                install_integration=False,
                supervisor_token="x",
                ha_config_dir=config,
            )
            self.assertTrue(import_moved_data(settings))
            self.assertTrue((data / "designs" / "a.json").exists())
            self.assertTrue((data / MARKER).exists())
            self.assertFalse((config / MOVE_DIR).exists())
            (config / MOVE_DIR).mkdir()
            self.assertFalse(import_moved_data(settings))


class LegacyIntegrationTests(unittest.TestCase):
    def test_removes_only_the_picpak_builder_integration(self):
        from eink_studio.ha_installer import _remove_legacy

        with tempfile.TemporaryDirectory() as tmp:
            legacy, other = Path(tmp) / "picpak", Path(tmp) / "other"
            for path, domain in ((legacy, "picpak"), (other, "something_else")):
                path.mkdir()
                (path / "manifest.json").write_text('{"domain": "%s"}' % domain)
            _remove_legacy(legacy)
            _remove_legacy(other)
            self.assertFalse(legacy.exists())
            self.assertTrue(other.exists())
