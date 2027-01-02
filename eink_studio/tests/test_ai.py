"""AI control: off means off, only what the user ticked, only on the screens the user chose."""

from __future__ import annotations

import base64
import importlib
import io
import json
import sys
import tempfile
import types
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import AsyncMock, patch

import voluptuous
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import ai, ai_keys, ai_tools
from eink_studio.config import Settings
from eink_studio.main import create_app
from eink_studio.rain import save_place
from eink_studio.routes import ai as ai_routes

EVERYTHING = dict.fromkeys(ai.PERMISSIONS, True)
INTEGRATION = ROOT / "eink_studio/app/eink_studio/integration/custom_components/eink_studio"


class AiCase(unittest.TestCase):
    token = None

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.settings = Settings(Path(self.tempdir.name), "error", False, self.token, None)
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        self.mine = self.client.post("/api/devices", json={"name": "Kitchen"}).json()["id"]
        self.other = self.client.post("/api/devices", json={"name": "Bedroom"}).json()["id"]
        self.app, self.key = self.connect("Claude")

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    def allow(self, **permissions):
        payload = {"enabled": True, "permissions": permissions, "screens": [self.mine]}
        self.assertEqual(self.client.put("/api/settings/ai", json=payload).status_code, 200)

    def connect(self, name):
        made = self.client.post("/api/settings/ai/apps", json={"name": name})
        self.assertEqual(made.status_code, 201, made.text)
        return made.json()["app"], made.json()["key"]

    def post(self, **request):
        headers = {"authorization": f"Bearer {self.key}", **request.pop("headers", {})}
        return self.client.post("/api/mcp", headers=headers, **request)

    def rpc(self, method, params=None, **headers):
        message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        return self.post(json=message, headers=headers)

    def call(self, name, /, **args):
        result = self.rpc("tools/call", {"name": name, "arguments": args}).json()["result"]
        text = result["content"][0]["text"]
        if result["isError"]:
            return text
        self.images = [base64.b64decode(c["data"]) for c in result["content"][1:]]
        return json.loads(text)

    def text_item(self, name="Note", text="Hello"):
        return self.call("save_item", type="text", name=name, values={"text": text})["id"]

    def screen(self, id_):
        return next(d for d in self.client.get("/api/devices").json() if d["id"] == id_)

    def show_by_hand(self, id_, assignment):
        body = {"device_ids": [id_], "assignment": assignment}
        self.assertEqual(self.client.post("/api/devices/assign", json=body).status_code, 200)


class SwitchTests(AiCase):
    def test_everything_is_off_at_first(self):
        now = self.client.get("/api/settings/ai").json()
        self.assertFalse(now["enabled"] or now["assist"] or any(now["permissions"].values()))
        self.assertEqual(now["screens"], [])
        for method in ("initialize", "tools/list"):
            self.assertIn("AI control is off", self.rpc(method).json()["error"]["message"])
        for name in ai_tools.TOOLS:
            self.assertIn("AI control is off", self.call(name))
        self.assertEqual(self.client.get("/api/ai/assist").json()["tools"], [])

    def test_switching_off_stops_a_connected_app_at_once(self):
        self.allow(**EVERYTHING)
        self.assertIsInstance(self.call("get_overview"), dict)
        self.client.put("/api/settings/ai", json={"enabled": False})
        self.assertIn("AI control is off", self.call("get_overview"))

    def test_each_permission_gives_only_its_own_tools(self):
        for permission in ai.PERMISSIONS:
            with self.subTest(permission):
                self.allow(**{key: key == permission for key in ai.PERMISSIONS})
                listed = {t["name"] for t in self.rpc("tools/list").json()["result"]["tools"]}
                for name, entry in ai_tools.TOOLS.items():
                    self.assertEqual(name in listed, entry.needs in (None, permission), name)
                    if entry.needs not in (None, permission):
                        self.assertIn("has not allowed", self.call(name))

    def test_every_tool_that_changes_something_needs_a_permission(self):
        for entry in ai_tools.TOOLS.values():
            if entry.changes:
                self.assertIn(entry.needs, ai.PERMISSIONS)

    def test_a_damaged_file_allows_nothing(self):
        for text in ("{", "[]", '{"enabled": "yes", "permissions": {"show": 1}, "screens": "all"}'):
            (self.settings.data_dir / ai.SETTINGS_FILE).write_text(text)
            now = ai.load(self.settings)
            self.assertFalse(now["enabled"] or any(now["permissions"].values()) or now["screens"])

    def test_wrong_settings_are_refused(self):
        for payload in (
            {},
            {"enabled": 1},
            {"permissions": {"firmware": True}},
            {"permissions": {"show": "yes"}},
            {"screens": ["nowhere"]},
            {"changes": []},
            {"apps": []},
        ):
            self.assertEqual(self.client.put("/api/settings/ai", json=payload).status_code, 422, payload)

    def test_no_tool_deletes_or_reaches_what_is_kept_out(self):
        source = Path(ai_tools.__file__).read_text()
        for never in ('"DELETE"', '"firmware', '"settings/ai', "/connect", "/wifi", '"button"'):
            self.assertNotIn(never, source)


class KeyTests(AiCase):
    def setUp(self):
        super().setUp()
        self.allow(**EVERYTHING)

    def status(self, authorization=None):
        headers = {} if authorization is None else {"authorization": authorization}
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        return self.client.post("/api/mcp", json=message, headers=headers).status_code

    def test_only_the_key_of_a_connected_app_opens_it(self):
        self.assertEqual(self.status(f"Bearer {self.key}"), 200)
        other = "A" if self.key[-1] != "A" else "B"
        for wrong in (
            None,
            "",
            "Bearer",
            self.key,
            f"Basic {self.key}",
            f"Bearer {self.key[:-1]}{other}",
            f"Bearer {self.key}x",
            f"Bearer {self.key[:-1]}",
            f"Bearer {self.app['id']}",
            f"Bearer {ai_keys._hash(self.key)}",
        ):
            self.assertEqual(self.status(wrong), 401, wrong)

    def test_a_refused_call_does_nothing(self):
        params = {
            "name": "save_item",
            "arguments": {"type": "text", "name": "Sneaky", "values": {"text": "A"}},
        }
        before = self.client.get("/api/designs").json()
        self.assertEqual(self.rpc("tools/call", params, authorization="Bearer no").status_code, 401)
        self.assertEqual(self.client.get("/api/designs").json(), before)

    def test_removing_one_app_leaves_the_others(self):
        _, second = self.connect("Other")
        gone = f"/api/settings/ai/apps/{self.app['id']}"
        self.assertEqual(self.client.delete(gone).status_code, 204)
        self.assertEqual(self.client.delete(gone).status_code, 404)
        self.assertEqual((self.status(f"Bearer {self.key}"), self.status(f"Bearer {second}")), (401, 200))
        self.assertEqual([a["name"] for a in self.client.get("/api/settings/ai").json()["apps"]], ["Other"])

    def test_the_key_is_shown_once_and_not_kept(self):
        self.status(f"Bearer {self.key}")
        for path in self.settings.data_dir.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.key.encode(), path.read_bytes(), path)
        shown = self.client.get("/api/settings/ai").text
        self.assertNotIn(self.key, shown)
        self.assertNotIn(ai_keys._hash(self.key), shown)
        self.assertNotEqual(self.connect("Second")[1], self.key)

    def test_last_used_is_kept_without_writing_every_call(self):
        self.assertIsNone(ai_keys.apps(self.settings)[0]["last_used"])
        self.status("Bearer wrong")
        self.assertIsNone(ai_keys.apps(self.settings)[0]["last_used"])
        self.status(f"Bearer {self.key}")
        first = ai_keys.apps(self.settings)[0]["last_used"]
        self.assertIsNotNone(first)
        with patch("eink_studio.ai_keys.write_json") as write:
            self.assertEqual(self.status(f"Bearer {self.key}"), 200)
        write.assert_not_called()

    def test_names(self):
        for wrong in ("", "  ", "x" * 41, 4, None, "a\u0000b"):
            answer = self.client.post("/api/settings/ai/apps", json={"name": wrong})
            self.assertEqual(answer.status_code, 422, wrong)
        self.assertEqual(
            self.client.post("/api/settings/ai/apps", json={"name": " claude "}).status_code, 409
        )
        for number in range(ai_keys.MAX_APPS - 1):
            self.connect(f"App {number}")
        self.assertEqual(self.client.post("/api/settings/ai/apps", json={"name": "More"}).status_code, 409)

    def test_a_damaged_file_opens_nothing(self):
        for text in ("{", "{}", '["x"]', '[{"id": "a", "name": "b", "created_at": "c", "hash": 1}]'):
            (self.settings.data_dir / ai_keys.KEYS_FILE).write_text(text)
            self.assertEqual(self.status(f"Bearer {self.key}"), 401)
            self.assertEqual(self.client.get("/api/settings/ai").json()["apps"], [])

    def test_the_address_from_before_the_keys_is_gone(self):
        # An integration that no longer asks for a login must find nothing in an app that knows no keys.
        self.assertIn(self.client.post("/api/ai/mcp", json={}).status_code, (404, 405))


class ScreenTests(AiCase):
    def setUp(self):
        super().setUp()
        self.allow(**EVERYTHING)

    def test_other_screens_are_not_seen_or_changed(self):
        item = self.text_item()
        self.assertEqual([s["name"] for s in self.call("get_overview")["screens"]], ["Kitchen"])
        for wanted in ("Bedroom", self.other):
            for name, args in (
                ("get_screen", {"screen": wanted}),
                ("show_on_screen", {"screens": ["Kitchen", wanted], "item": item}),
                ("send_message", {"screens": [wanted], "message": "Hi"}),
                ("control_screen", {"screen": wanted, "action": "pause"}),
                ("update_screen", {"screen": wanted, "name": "Mine"}),
                ("save_rule", {"name": "R", "item": item, "screens": [wanted], "at": "08:00"}),
            ):
                self.assertIn("There is no screen", self.call(name, **args), name)
        self.assertIsNone(self.screen(self.mine)["current_item"])
        self.assertIsNone(self.screen(self.other)["current_item"])

    def test_a_playlist_of_a_group_is_moved_only_with_every_screen_of_it(self):
        self.text_item("A")
        self.text_item("B")
        playlist = self.call("save_playlist", name="Day", items=["A", "B"])["id"]
        ids = [self.mine, self.other]
        group = self.client.post("/api/groups", json={"name": "Wall", "device_ids": ids, "gap_mm": 0})
        self.assertEqual(group.status_code, 201, group.text)
        together = {"type": "playlist", "playlist_id": playlist, "slice": {"count": 2}}
        reply = self.client.post("/api/devices/assign", json={"device_ids": ids, "assignment": together})
        self.assertEqual(reply.status_code, 200, reply.text)
        for action in ("next", "pause"):
            said = self.call("control_screen", screen="Kitchen", action=action)
            self.assertIn("a screen that AI may not control", said)
        self.assertEqual(self.screen(self.other)["current_item"]["name"], "A")
        self.assertFalse(self.screen(self.other)["paused"])

    def test_an_item_of_another_screen_is_left_alone(self):
        item = self.text_item()
        combo = self.call("save_item", type="combo", name="Two", values={"first": item, "second": item})["id"]
        playlist = self.call("save_playlist", name="List", items=[item])["id"]
        rule = {"name": "R", "design_id": item, "trigger": {"type": "time", "at": "08:00"}}
        ways = {
            "on it": lambda: self.show_by_hand(self.other, {"type": "item", "item_id": item}),
            "in a combination": lambda: self.show_by_hand(self.other, {"type": "item", "item_id": combo}),
            "in its playlist": lambda: self.show_by_hand(
                self.other, {"type": "playlist", "playlist_id": playlist}
            ),
        }
        for name, way in ways.items():
            with self.subTest(name):
                way()
                self.assertIn("may not control", self.call("save_item", item=item, values={"text": "No"}))
                self.show_by_hand(self.other, None)
                self.client.post(
                    f"/api/devices/{self.other}/show", json={"item_id": self.text_item("Free " + name)}
                )
                self.show_by_hand(self.other, None)
                self.assertIsInstance(self.call("save_item", item=item, values={"text": "Yes"}), dict)
        self.client.post("/api/rules", json={**rule, "target_device_ids": [self.other]})
        self.assertIn("may not control", self.call("save_item", item=item, values={"text": "No"}))
        self.assertIn("may not control", self.call("save_rule", rule="R", at="09:00"))

    def test_what_a_screen_returns_to_counts_too(self):
        item, brief = self.text_item(), self.text_item("Brief")
        self.show_by_hand(self.other, {"type": "item", "item_id": item})
        body = {"action": "temporary", "item_id": brief, "duration": "hour"}
        self.client.post(f"/api/devices/{self.other}/playback", json=body)
        for wanted in (item, brief):
            self.assertIn("may not control", self.call("save_item", item=wanted, name="No"))

    def test_a_button_of_another_screen_counts_too(self):
        item = self.text_item()
        settings = self.screen(self.other)["settings"]
        settings["button"]["long"] = {"action": "show_item", "item_id": item}
        self.assertEqual(
            self.client.put(f"/api/devices/{self.other}/settings", json=settings).status_code, 200
        )
        self.assertIn("may not control", self.call("save_item", item=item, name="No"))

    def test_a_shared_playlist_is_left_alone(self):
        item = self.text_item()
        self.call("save_playlist", name="List", items=[item])
        self.show_by_hand(self.other, {"type": "playlist", "playlist_id": self.playlist("List")["id"]})
        self.assertIn("may not control", self.call("save_playlist", playlist="List", name="No"))
        line = self.call("get_overview")["playlists"][-1]
        self.assertTrue(line["also_on_screens_ai_may_not_control"])
        self.assertNotIn("Bedroom", json.dumps(line))

    def playlist(self, name):
        return next(p for p in self.client.get("/api/playlists").json() if p["name"] == name)


class ToolTests(AiCase):
    def setUp(self):
        super().setUp()
        self.allow(**EVERYTHING)

    def test_make_preview_and_show_an_item(self):
        before = len(self.client.get("/api/designs").json())
        self.call("preview_item", type="text", values={"text": "Try"}, orientation="portrait")
        self.assertEqual(Image.open(io.BytesIO(self.images[0])).size, (300, 400))
        self.assertEqual(len(self.client.get("/api/designs").json()), before)
        self.text_item("Groceries", "Milk")
        self.assertEqual(Image.open(io.BytesIO(self.images[0])).size, (400, 300))
        shown = self.call("show_on_screen", screens=["kitchen"], item="groceries")
        self.assertEqual(shown["screens"][0]["shows"], "Groceries")
        entry = self.client.get(f"/api/devices/{self.mine}/activity").json()[0]
        self.assertEqual((entry["kind"], entry["by"]), ("shown", "ai"))
        self.assertIn(
            "Showed Groceries on Kitchen", self.client.get("/api/settings/ai").json()["changes"][0]["text"]
        )
        self.show_by_hand(self.mine, {"type": "item", "item_id": self.text_item("Mine")})
        self.assertNotIn("by", self.client.get(f"/api/devices/{self.mine}/activity").json()[0])

    def test_only_what_is_given_changes(self):
        item = self.text_item("Note", "One")
        self.call("save_item", item=item, values={"size": "L"})
        config = self.client.get(f"/api/designs/{item}").json()["config"]
        self.assertEqual((config["text"], config["size"]), ("One", "L"))

    def test_wrong_input_says_what_is_right(self):
        for args, says in (
            ({"type": "text", "name": "A", "values": {"size": "huge"}}, "S, M, L, XL"),
            ({"type": "text", "name": "A", "values": {"colour": "red"}}, "has no value"),
            ({"type": "text", "name": "A"}, "needs values for text"),
            ({"type": "reminders", "name": "A"}, "or a source"),
            ({"type": "weather", "name": "A"}, "needs a source"),
            ({"type": "sensor", "name": "A", "values": {"entity_id": "sensor.x"}}, "has no value"),
            ({"type": "text", "name": "A", "source": {"kind": "todo", "id": "todo.x"}}, "write its values"),
            ({"type": "photo", "name": "A"}, "type can be"),
            ({"type": "text", "surprise": 1}, "does not know surprise"),
            ({"name": 4}, "must be of type string"),
        ):
            self.assertIn(says, self.call("save_item", **args), args)
        self.assertIn("needs screens", self.call("show_on_screen", item="x"))
        self.assertIn("no such tool", self.call("delete_item"))

    def test_every_type_can_be_made_as_described(self):
        note = self.text_item()
        samples = {
            "text": {"text": "A"},
            "notification": {"title": "A", "subtitle": "B"},
            "agenda": {"events": "09:00  Coffee"},
            "reminders": {"items": "Milk"},
            "weekly_menu": {"days": "Soup"},
            "sensor": {"friendly_name": "Hall", "value": "20", "unit": "°C"},
            "combo": {"first": note, "second": "Note"},
            "countdown": {"title": "Holiday", "until": "2030-07-18"},
            "birthdays": {"people": "Emma 12-03-2018"},
            "waste": {"events": "5-1 Paper"},
        }
        kinds = {kind["type"]: kind for kind in self.call("describe_item_types")["types"]}
        self.assertEqual(set(kinds) - set(samples), {"weather", "obsidian", "prices", "rooms"})
        for type_, values in samples.items():
            for key, value in kinds[type_]["values"].items():
                self.assertTrue(
                    "default" not in value or value["default"] in value.get("options", [value["default"]]),
                    key,
                )
            self.assertIsInstance(self.call("save_item", type=type_, name=type_, values=values), dict, type_)

    def test_the_rain_needs_no_weather_service(self):
        self.assertEqual(self.call("find_sources", kind="rain"), {"connected": False})
        save_place(self.settings.data_dir, (52.1, 5.18))
        self.assertEqual(self.call("find_sources", kind="rain"), {"connected": True})
        with patch("eink_studio.rain.fetch", return_value="109|13:00\n000|13:05"):
            made = self.call("save_item", type="weather", name="Rain", source={"kind": "rain"})
        saved = self.client.get(f"/api/designs/{made['id']}").json()
        self.assertEqual(saved["config"]["period"], "2 hours")
        self.assertEqual(len(saved["config"]["rain"].splitlines()), 2)
        self.assertEqual(saved["source_refresh"]["interval_minutes"], 15)  # a shower does not wait an hour
        self.assertIsInstance(self.call("save_item", item="Rain", values={"warning_colour": "none"}), dict)
        self.assertIn("can be", self.call("save_item", item="Rain", values={"accent_colour": "none"}))

    def test_photos_are_not_changed(self):
        out = io.BytesIO()
        Image.new("RGB", (400, 300), "red").save(out, format="PNG")
        saved = self.client.post(
            "/api/designs", data={"name": "Beach"}, files={"file": ("a.png", out.getvalue())}
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertFalse(self.call("get_item", item="Beach")["can_be_changed_by_ai"])
        self.assertIn("cannot change photos", self.call("save_item", item="Beach", name="Sea"))

    def test_two_items_with_one_name_ask_for_an_id(self):
        first, second = self.text_item("Same"), self.text_item("Same")
        answer = self.call("get_item", item="Same")
        self.assertIn(first, answer)
        self.assertIn(second, answer)

    def test_for_an_hour_and_back(self):
        stays, brief = self.text_item("Stays"), self.text_item("Brief")
        self.call("show_on_screen", screens=["Kitchen"], item=stays)
        shown = self.call("show_on_screen", screens=["Kitchen"], item=brief, how_long="hour")
        self.assertTrue(shown["screens"][0]["temporary"])
        back = self.call("control_screen", screen="Kitchen", action="return")
        self.assertEqual((back["screen"]["shows"], back["screen"]["temporary"]), ("Stays", False))

    def test_messages_are_temporary_and_use_one_item_again(self):
        stays = self.text_item("Stays")
        self.call("show_on_screen", screens=["Kitchen"], item=stays)
        for text in ("One", "Two", "Three"):
            self.assertEqual(
                self.call("send_message", screens=["Kitchen"], message=text)["shown_on"], ["Kitchen"]
            )
            self.call("control_screen", screen="Kitchen", action="return")
        names = [item["name"] for item in self.client.get("/api/designs").json()]
        self.assertEqual(names.count("Message from AI"), 1)
        self.assertEqual(self.screen(self.mine)["current_item"]["name"], "Stays")

    def test_playlist_with_times_and_controls(self):
        self.text_item("A")
        self.text_item("B")
        times = [{"item": "B", "days": [0, 1], "from": "07:00", "to": "09:00"}]
        made = self.call("save_playlist", name="Day", items=["A", "B"], interval_seconds=600, times=times)
        self.call("save_playlist", playlist="Day", quiet_from="22:00", quiet_to="07:00")
        saved = next(p for p in self.client.get("/api/playlists").json() if p["id"] == made["id"])
        self.assertEqual((saved["interval_seconds"], saved["quiet_start"]), (600, "22:00"))
        self.assertEqual(len(saved["item_settings"]), 1)
        self.call("show_on_screen", screens=["Kitchen"], playlist="Day")
        self.assertEqual(self.call("control_screen", screen="Kitchen", action="next")["screen"]["shows"], "B")
        self.assertTrue(self.call("control_screen", screen="Kitchen", action="pause")["screen"]["paused"])

    def test_a_rule_is_always_off(self):
        self.text_item("Agenda")
        args = {"name": "Morning", "item": "Agenda", "screens": ["Kitchen"]}
        self.assertFalse(self.call("save_rule", **args, at="07:30", duration="1800")["enabled"])
        rule = next(r for r in self.client.get("/api/rules").json() if r["name"] == "Morning")
        self.client.put(f"/api/rules/{rule['id']}", json={**rule, "enabled": True})
        changed = self.call("save_rule", rule="Morning", entities=["light.hall"], to_state="on")
        self.assertFalse(changed["enabled"])
        self.assertEqual(changed["trigger"]["entity_id"], "light.hall")
        warm = self.call("save_rule", rule="Morning", entities=["sensor.hall"], above=25, duration="7200")
        self.assertEqual(warm["trigger"], {"type": "state", "entity_id": "sensor.hall", "above": 25})
        cold = self.call("save_rule", rule="Morning", below=17.5)
        self.assertEqual(cold["trigger"], {"type": "state", "entity_id": "sensor.hall", "below": 17.5})
        week = self.call("save_rule", rule="Morning", at="07:30", days=[0, 1])
        self.assertEqual(week["trigger"], {"type": "time", "at": "07:30", "days": [0, 1]})
        self.assertIn("must be of type number", self.call("save_rule", rule="Morning", above=True))
        done = self.call(
            "save_rule", rule="Morning", entities=["sensor.w"], below=5, for_minutes=3, duration="until_press"
        )
        self.assertEqual((done["trigger"]["for_minutes"], done["duration"]), (3, "until_press"))
        at_once = self.call("save_rule", rule="Morning", for_minutes=0)
        self.assertEqual(at_once["trigger"], {"type": "state", "entity_id": "sensor.w", "below": 5})

    def test_a_rule_for_when_a_bin_goes_out(self):
        self.call("save_item", type="waste", name="Bins", values={"events": "every Tuesday Organic"})
        args = {"name": "Bins", "item": "Bins", "screens": ["Kitchen"], "waste": "day_before"}
        made = self.call("save_rule", **args, at="17:00", until="09:00")
        evening = {"type": "time", "at": "17:00", "until": "09:00", "waste": "day_before"}
        self.assertEqual((made["trigger"], made["enabled"]), (evening, False))
        later = self.call("save_rule", rule="Bins", at="18:00")
        self.assertEqual(later["trigger"], {**evening, "at": "18:00"})
        short = self.call("save_rule", rule="Bins", days=[0], duration="3600")
        self.assertEqual(short["trigger"], {"type": "time", "at": "18:00", "days": [0]})
        self.assertEqual(short["duration"], 3600)

    def test_screen_settings_leave_the_rest(self):
        before = self.screen(self.mine)["settings"]
        self.call("update_screen", screen="Kitchen", checkin_minutes=30, quiet_from="22:00", quiet_to="07:00")
        self.call("update_screen", screen="Kitchen", name="Cook", orientation="portrait")
        now = self.screen(self.mine)
        self.assertEqual((now["name"], now["settings"]["checkin_minutes"]), ("Cook", 30))
        self.assertEqual(now["settings"]["quiet"], {"from": "22:00", "to": "07:00"})
        self.assertEqual(now["settings"]["button"], before["button"])
        self.call("update_screen", screen="Cook", quiet_from="", quiet_to="")
        self.assertEqual(self.screen(self.mine)["settings"]["quiet"], {"from": None, "to": None})
        self.assertIn("can be", self.call("update_screen", screen="Cook", checkin_minutes=7))
        self.assertIsNotNone(self.call("get_screen", screen="Cook")["colours"])


class SourceTests(AiCase):
    token = "synthetic"

    def setUp(self):
        with patch("eink_studio.ha_client._ha_api_get", AsyncMock(return_value=[])):
            super().setUp()

    def fake(self):
        states = [{"entity_id": "todo.shopping", "state": "2", "attributes": {"friendly_name": "Shopping"}}]

        async def get(settings, path, *_):
            return states if path == "states" else states[0]

        tasks = [{"summary": "Milk"}, {"summary": "Old", "status": "completed"}]
        answer = {"service_response": {"todo.shopping": {"items": tasks}}}
        return patch.multiple(
            "eink_studio.ha_client", _ha_api_get=get, _ha_api_post=AsyncMock(return_value=answer)
        )

    def test_an_item_follows_a_list(self):
        with self.fake():
            self.allow(**EVERYTHING)
            found = self.call("find_sources", kind="todo", query="shop")["sources"]
            self.assertEqual([s["id"] for s in found], ["todo.shopping"])
            source = {"kind": "todo", "id": found[0]["id"]}
            made = self.call("save_item", type="reminders", name="List", source=source, values={"scale": "L"})
            self.assertTrue(made["follows_a_source"])
            saved = self.client.get(f"/api/designs/{made['id']}").json()
            self.assertEqual((saved["config"]["items"], saved["config"]["scale"]), ("Milk", "L"))
            self.assertEqual(saved["source_refresh"]["todo_entity"], "todo.shopping")
            self.assertIn("comes from the source", self.call("save_item", item="List", values={"items": "X"}))
            self.call("save_item", item="List", source={"kind": "none"}, values={"items": "X"})
            saved = self.client.get(f"/api/designs/{made['id']}").json()
            self.assertEqual((saved["config"]["items"], saved["source_refresh"]), ("X", None))

    def test_data_needs_its_own_permission(self):
        with self.fake():
            self.allow(**{**EVERYTHING, "sources": False})
            source = {"kind": "todo", "id": "todo.shopping"}
            for name in ("preview_item", "save_item"):
                answer = self.call(
                    name, type="reminders", source=source, **({"name": "L"} if name == "save_item" else {})
                )
                self.assertIn("Look up your data", answer)

    def test_the_rooms_of_the_house(self):
        attrs = {"friendly_name": "Hall", "device_class": "temperature", "unit_of_measurement": "°C"}
        states = [{"entity_id": "sensor.hall", "state": "18.1", "attributes": attrs}]

        async def get(settings, path, *_):
            return states if path == "states" else {}

        places = AsyncMock(return_value="sensor.hall\tHall\tGround floor")
        with patch.multiple("eink_studio.ha_client", _ha_api_get=get, _ha_template=places):
            self.allow(**EVERYTHING)
            self.assertEqual(self.call("find_sources", kind="rooms")["sources"][0]["id"], "sensor.hall")
            made = self.call("save_item", type="rooms", name="House", source={"kind": "rooms"})
            saved = self.client.get(f"/api/designs/{made['id']}").json()
            self.assertEqual(saved["config"]["rooms"], "sensor.hall|Hall|Ground floor|15|21")
            self.assertEqual(saved["config"]["readings"], "sensor.hall 18")
            self.assertEqual(saved["source_refresh"]["interval_minutes"], 30)
            # Which sensors it reads is part of the user's data, also in an item that is already there.
            self.allow(**{**EVERYTHING, "sources": False})
            mine = {"rooms": "sensor.hall|Mine"}
            self.assertIn("Look up your data", self.call("save_item", item="House", values=mine))
            self.assertIn("Look up your data", self.call("preview_item", item="House", values=mine))
            self.assertIsInstance(self.call("save_item", item="House", values={"zone_colour": "red"}), dict)


class McpTests(AiCase):
    def test_handshake(self):
        self.allow()
        result = self.rpc("initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
        self.assertEqual(
            (result["protocolVersion"], result["serverInfo"]["name"]), ("2025-06-18", "eink-studio")
        )
        newest = self.rpc("initialize", {"protocolVersion": "1999-01-01"}).json()["result"]
        self.assertEqual(newest["protocolVersion"], "2025-11-25")
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        self.assertEqual(self.post(json=note).status_code, 202)
        self.assertEqual(self.rpc("ping").json()["result"], {})
        self.assertEqual(self.rpc("resources/list").json()["error"]["code"], -32601)
        self.assertEqual(self.client.get("/api/mcp").status_code, 405)

    def test_websites_and_nonsense_are_refused(self):
        self.allow(**EVERYTHING)
        self.assertEqual(self.rpc("tools/list", origin="https://evil.example").status_code, 403)
        self.assertEqual(self.rpc("tools/list", origin="null").status_code, 403)
        self.assertEqual(self.rpc("tools/list", origin="http://localhost:6274").status_code, 200)
        call = {"name": "get_overview"}
        refused = self.client.post("/api/ai/assist", json=call, headers={"origin": "https://evil.example"})
        self.assertEqual(refused.status_code, 403)
        for body in (b"", b"[]", b"[" * 100_000, b'{"id": 1}'):
            self.assertEqual(self.post(content=body).status_code, 400)
        self.assertEqual(self.post(content=b" " * 600_000).status_code, 413)

    def test_a_broken_tool_does_not_tell_its_insides(self):
        self.allow(**EVERYTHING)
        with patch("eink_studio.ai_tools.Call.items", side_effect=RuntimeError("secret path")):
            with self.assertLogs("eink_studio.ai_tools", "ERROR"):
                self.assertNotIn("secret", self.call("get_overview"))

    def test_assist_needs_its_own_switch(self):
        self.allow(**EVERYTHING)
        self.assertEqual(self.client.get("/api/ai/assist").json()["tools"], [])
        call = {"name": "send_message", "arguments": {"screens": ["Kitchen"], "message": "Dinner"}}
        self.assertIn("Assist may not", self.client.post("/api/ai/assist", json=call).json()["error"])
        self.client.put("/api/settings/ai", json={"assist": True})
        names = {t["name"] for t in self.client.get("/api/ai/assist").json()["tools"]}
        self.assertEqual(names, {"get_overview", "show_on_screen", "control_screen", "send_message"})
        done = self.client.post("/api/ai/assist", json=call).json()
        self.assertEqual(done["result"]["shown_on"], ["Kitchen"])
        rest = self.client.post("/api/ai/assist", json={"name": "save_item", "arguments": {}}).json()
        self.assertIn("no such tool", rest["error"])


def load_integration():
    """The integration's module with just enough of Home Assistant around it."""
    names = ["homeassistant", "homeassistant.components", "homeassistant.components.http"]
    names += ["homeassistant.exceptions", "homeassistant.helpers", "homeassistant.helpers.llm"]
    fakes = {name: types.ModuleType(name) for name in names}
    llm = fakes["homeassistant.helpers.llm"]
    fakes["homeassistant.helpers"].llm = llm

    class View:
        def json(self, data, status_code=200):
            return status_code, data

    @dataclass(slots=True, kw_only=True)
    class API:
        hass: object
        id: str
        name: str

    @dataclass
    class APIInstance:
        api: object
        api_prompt: str
        llm_context: object
        tools: list

    registered = {}

    def register(hass, api):
        registered[api.id] = api
        return lambda: registered.pop(api.id)

    llm.vol, llm.API, llm.APIInstance, llm.Tool = voluptuous, API, APIInstance, type("Tool", (), {})
    llm.async_register_api, llm.registered = register, registered
    fakes["homeassistant.components.http"].HomeAssistantView = View
    fakes["homeassistant.exceptions"].HomeAssistantError = type("HomeAssistantError", (Exception,), {})
    package = types.ModuleType("studio_ai_test")
    package.__path__ = [str(INTEGRATION)]
    with patch.dict(sys.modules, {**fakes, "studio_ai_test": package}):
        return importlib.import_module("studio_ai_test.ai_access")


access = load_integration()


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    def view(self, api):
        hass = types.SimpleNamespace(data={"eink_studio": {"entry": types.SimpleNamespace(api=api)}})
        return access.McpView(hass, "eink_studio")

    def request(self, key="eink_" + "k" * 43, body=b"{}", length=None, user=None):
        class Request(dict):
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            content_length = len(body) if length is None else length
            read = AsyncMock(return_value=body)

        return Request(hass_user=user) if user else Request()

    async def test_the_app_checks_the_key_not_home_assistant(self):
        api = types.SimpleNamespace(async_mcp=AsyncMock(return_value=(200, b"{}")))
        view = self.view(api)
        self.assertFalse(view.requires_auth)
        refused = type("Refused", (Exception,), {})
        with patch.object(access, "wrong_key", refused):
            for key in (None, "", "eink_short", "eink_" + "k" * 44, "a.home.assistant.token"):
                request = self.request(key)
                with self.assertRaises(refused):
                    await view.post(request)
                request.read.assert_not_awaited()
            # A login of Home Assistant is not a break-in, but it does not open this either.
            self.assertEqual((await view.post(self.request("a.b.c", user="admin")))[0], 401)
            self.assertEqual((await view.post(self.request(length=10**7)))[0], 413)
            api.async_mcp.assert_not_awaited()
            with patch.object(access, "respond", lambda status, body: (status, body)):
                self.assertEqual(await view.post(self.request(body=b"x")), (200, b"{}"))
            api.async_mcp.assert_awaited_once_with(b"x", "eink_" + "k" * 43)
            api.async_mcp.return_value = (401, b"{}")
            with self.assertRaises(refused):
                await view.post(self.request())
            api.async_mcp.side_effect = access.HomeAssistantError("gone")
            self.assertEqual((await view.post(self.request()))[0], 502)

    def test_app_and_integration_agree_on_keys_and_address(self):
        self.assertEqual(access.BEARER.pattern, ai_keys.BEARER.pattern)
        self.assertIn('"{self.base_url}' + ai_routes.MCP_PATH + '"', (INTEGRATION / "api.py").read_text())

    async def test_assist_gets_the_tools_of_the_app(self):
        described = [entry.public() for entry in ai_tools.TOOLS.values() if entry.assist]
        api = types.SimpleNamespace(
            async_assist_tools=AsyncMock(return_value={"tools": described, "note": "Hi"}),
            async_assist_call=AsyncMock(return_value={"result": {}}),
        )
        remove = access.register_assist(None, "eink_studio", api)
        instance = await access.llm.registered["eink_studio"].async_get_api_instance(None)
        show = next(t for t in instance.tools if t.name == "eink_show_on_screen")
        args = {"screens": ["Kitchen"], "item": "Note", "how_long": "hour"}
        self.assertEqual(show.parameters(args), args)
        with self.assertRaises(voluptuous.Invalid):
            show.parameters({"screens": ["Kitchen"], "how_long": "forever"})
        await show.async_call(None, types.SimpleNamespace(tool_args=args), None)
        api.async_assist_call.assert_awaited_once_with("show_on_screen", args)
        api.async_assist_tools.side_effect = access.HomeAssistantError("gone")
        self.assertEqual((await access.llm.registered["eink_studio"].async_get_api_instance(None)).tools, [])
        remove()
        self.assertEqual(access.llm.registered, {})


if __name__ == "__main__":
    unittest.main()
