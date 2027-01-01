"""The library as one file: what goes out, and that nothing in a file that comes in is trusted."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import library_file  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

SOME = "ab" * 16


def picture(size=(640, 480), colour="red", kind="PNG"):
    out = io.BytesIO()
    image = Image.new("RGB", size, "white")
    image.paste(colour, (0, 0, size[0] // 3, size[1]))
    image.save(out, kind)
    return out.getvalue()


class Home:
    """An app of its own, with an empty library."""

    def __init__(self, test):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.settings = Settings(self.data, "error", False, None, None)
        (self.data / "examples_added").write_text("")
        (self.data / "example_rule_added").write_text("")
        self.client = TestClient(create_app(self.settings))
        self.test = test

    def get(self, path):
        reply = self.client.get(f"/api/{path}")
        self.test.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def made(self, reply):
        self.test.assertEqual(reply.status_code, 201, reply.text)
        return reply.json()

    def template(self, name, kind, files=None, **values):
        data = {"name": name, "template_id": kind, "values": json.dumps(values)}
        return self.made(self.client.post("/api/designs/template", data=data, files=files))["id"]

    def send(self, data, part=100_000):
        for offset in range(0, max(1, len(data)), part):
            reply = self.client.put(
                f"/api/library/import?offset={offset}", content=data[offset : offset + part]
            )
            self.test.assertEqual(reply.status_code, 200, reply.text)
        return self.client.post("/api/library/import")

    def bring(self, data):
        reply = self.send(data)
        self.test.assertEqual(reply.status_code, 202, reply.text)
        for _ in range(600):
            state = self.get("library/import")
            if state["state"] != "working":
                break
            time.sleep(0.05)
        self.test.assertEqual(state["state"], "done", state)
        return state


def packed(items=(), playlists=(), rules=(), files=None, **more):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        for name, data in (files or {}).items():
            pack.writestr(name, data)
        manifest = {"format": "eink-studio-library", "version": 1, **more}
        manifest |= {"items": list(items), "playlists": list(playlists), "rules": list(rules)}
        pack.writestr("manifest.json", json.dumps(manifest))
    return out.getvalue()


class RoundTrip(unittest.TestCase):
    def test_everything_comes_along(self):
        old, new = Home(self), Home(self)
        note = old.template("Note", "text", title="Milk", body="and bread")
        file = {"file": ("beach.png", picture(), "image/png")}
        photo = old.made(old.client.post("/api/designs", data={"name": "Beach"}, files=file))["id"]
        look = {
            "adjust": {"brightness": 12, "contrast": -5},
            "crop": {"portrait": {"cx": 0.4, "cy": 0.5, "zoom": 1.5}},
            "mat": {"colour": "red"},
            "colour_style": "classic",
        }
        self.assertEqual(old.client.put(f"/api/designs/{photo}", json=look).status_code, 200)
        drawing = old.template(
            "Sketch",
            "drawing",
            {
                "file": ("d.png", picture((1200, 900), "black"), "image/png"),
                "layer": ("l.png", picture((1200, 900), "yellow"), "image/png"),
            },
        )
        both = old.template("Both", "combo", first=note, second=photo)
        playlist = old.made(
            old.client.post(
                "/api/playlists",
                json={
                    "name": "Day",
                    "design_ids": [photo, both, note],
                    "interval_seconds": 900,
                    "item_settings": {note: {"seconds": 120}},
                    "quiet_start": "22:00",
                    "quiet_end": "07:00",
                    "target_device_ids": ["simulator"],
                },
            )
        )
        trigger = {"type": "time", "at": "07:30", "days": [0, 4]}
        old.made(
            old.client.post(
                "/api/rules",
                json={"name": "Morning", "design_id": note, "trigger": trigger, "duration": 3600},
            )
        )
        reply = old.client.get("/api/library/export")
        self.assertEqual(reply.headers["content-type"], "application/zip")
        self.assertEqual(list(old.data.glob("library-export-*")), [])

        there = new.template("Mine", "text", title="Stays", body="")
        result = new.bring(reply.content)
        self.assertEqual((result["items"], result["playlists"], result["rules"]), (4, 1, 1))
        self.assertEqual((result["skipped"], result["without_source"]), ([], 0))
        items = {item["name"]: item for item in new.get("designs")}
        self.assertEqual(items["Mine"]["id"], there)
        self.assertFalse({i["id"] for i in items.values()} & {note, photo, drawing, both})
        self.assertEqual([i["name"] for i in new.get("designs")][-1], "Mine")
        self.assertEqual(items["Note"]["config"], old.get(f"designs/{note}")["config"])
        before = old.get(f"designs/{photo}")
        for key in ("adjust", "crop", "mat", "colour_style"):
            self.assertEqual(items["Beach"][key], before[key], key)
        self.assertEqual(
            items["Both"]["config"] | {"first": items["Note"]["id"], "second": items["Beach"]["id"]},
            items["Both"]["config"],
        )
        for name in ("full.png", "drawing.png"):
            shown = [
                Image.open(h.data / "designs" / i / name).convert("RGB")
                for h, i in ((old, drawing), (new, items["Sketch"]["id"]))
            ]
            self.assertEqual(shown[0].tobytes(), shown[1].tobytes(), name)
        day = new.get("playlists")[0]
        names = {item["id"]: item["name"] for item in items.values()}
        self.assertEqual([names[i] for i in day["design_ids"]], ["Beach", "Both", "Note"])
        self.assertEqual(day["item_settings"], {items["Note"]["id"]: {"seconds": 120}})
        self.assertEqual((day["quiet_start"], day["target_device_ids"]), ("22:00", []))
        self.assertNotEqual(day["id"], playlist["id"])
        rule = new.get("rules")[0]
        self.assertEqual((rule["trigger"], rule["duration"]), (trigger, 3600))
        self.assertEqual((rule["enabled"], rule["target_device_ids"]), (False, []))
        self.assertFalse((new.data / "library-import.zip").exists())

    def test_the_link_of_an_album_stays_here(self):
        old = Home(self)
        file = {"file": ("a.png", picture(), "image/png")}
        photo = old.made(old.client.post("/api/designs", data={"name": "Album"}, files=file))["id"]
        folder = old.data / "designs" / photo
        design = json.loads((folder / "design.json").read_text())
        design["album"] = {"order": "shuffle", "title": "Summer"}
        (folder / "design.json").write_text(json.dumps(design))
        (folder / "album.json").write_text(json.dumps({"link": "https://example.test/secret"}))
        data = old.client.get("/api/library/export").content
        with zipfile.ZipFile(io.BytesIO(data)) as pack:
            everything = b"".join(pack.read(name) for name in pack.namelist())
        self.assertNotIn(b"secret", everything)
        self.assertNotIn(b"Summer", everything)

    def test_a_source_that_is_not_here(self):
        item = {
            "id": SOME,
            "name": "Milk",
            "template": "reminders",
            "config": {"list": "Shopping", "items": "Milk"},
            "source_refresh": {"enabled": True, "interval_minutes": 60, "todo_entity": "todo.shopping"},
        }
        home = Home(self)
        self.assertEqual(home.bring(packed([item]))["without_source"], 1)
        made = home.get("designs")[0]
        self.assertIsNone(made["source_refresh"])
        self.assertEqual(made["config"]["items"], "Milk")

    def test_rooms_without_home_assistant(self):
        item = {
            "id": SOME,
            "name": "House",
            "template": "rooms",
            "config": {"rooms": "sensor.hall|Hall||15|21", "readings": "sensor.hall 18"},
            "source_refresh": {"enabled": True, "interval_minutes": 30, "rooms": True},
        }
        home = Home(self)
        self.assertEqual(home.bring(packed([item]))["without_source"], 1)
        made = home.get("designs")[0]
        self.assertIsNone(made["source_refresh"])
        self.assertEqual(made["config"]["readings"], "sensor.hall 18")


class NotTrusted(unittest.TestCase):
    def setUp(self):
        self.home = Home(self)

    def refused(self, data, words="not a library file"):
        reply = self.home.send(data)
        self.assertEqual(reply.status_code, 422, reply.text)
        self.assertIn(words, reply.json()["detail"])
        self.assertFalse((self.home.data / "library-import.zip").exists())
        self.assertEqual(self.home.get("library/import"), {"state": "idle"})

    def test_other_files(self):
        self.refused(b"")
        self.refused(b"hello")
        self.refused(packed(format="other"))
        self.refused(packed(version=2), "newer E-Ink Studio")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as pack:
            pack.writestr("manifest.json", "[" * 100_000)
        self.refused(out.getvalue())

    def test_pictures_only_from_their_own_place(self):
        (self.home.data / "secret.txt").write_text("secret")
        photo = {"name": "P", "template": "photo", "config": {}}
        wrong = ["../../secret", "/etc/passwd", "AB" * 16, 7, None, SOME]
        files = {"../../evil.png": picture(), "items/../../evil.png": picture()}
        result = self.home.bring(packed([{**photo, "id": i} for i in wrong], files=files))
        self.assertEqual((result["items"], len(result["skipped"])), (0, len(wrong)))
        self.assertEqual(self.home.get("designs"), [])
        self.assertFalse(list(self.home.data.parent.glob("evil*")))

    def test_damaged_and_huge_pictures(self):
        name = f"items/{SOME}/original.jpg"
        photo = [{"id": SOME, "name": "P", "template": "photo", "config": {}}]
        bomb = io.BytesIO()
        Image.new("1", (9000, 9000)).save(bomb, "PNG")
        for data, words in ((b"no picture", "damaged"), (bomb.getvalue(), "too large")):
            result = self.home.bring(packed(photo, files={name: data}))
            self.assertIn(words, result["skipped"][0]["reason"])
        with patch.object(library_file, "MAX_UPLOAD", 1000):
            reply = self.home.send(packed(photo, files={name: bytes(100_000)}))
            self.assertEqual(reply.status_code, 202)
            while (state := self.home.get("library/import"))["state"] == "working":
                time.sleep(0.05)
        self.assertIn("too large", state["skipped"][0]["reason"])

    def test_one_bad_row_does_not_stop_the_others(self):
        good = {"id": SOME, "name": "Good", "template": "text", "config": {"title": "Hi"}}
        items = [
            {"id": "cd" * 16, "name": "Odd", "template": "unknown", "config": {}},
            {"id": "ef" * 16, "name": "Odd", "template": "text", "config": {"title": ["a"]}},
            {"id": "aa" * 16, "name": "Half", "template": "combo", "config": {"first": SOME, "second": "x"}},
            {"id": "bb" * 16, "name": 5, "template": "text", "config": {}},
            good,
            {**good, "id": "cc" * 16, "name": "Look", "colour_style": "odd", "mat": 5},
        ]
        playlists = [
            {"name": "None", "design_ids": ["dd" * 16]},
            {"name": "One", "design_ids": [SOME, "dd" * 16], "item_settings": 5},
            {"name": "Two", "design_ids": [SOME, "dd" * 16], "item_settings": {"x": 1}},
        ]
        rules = [
            {"name": "Gone", "design_id": "dd" * 16, "trigger": {"type": "time", "at": "07:00"}},
            {"name": "Odd", "design_id": SOME, "trigger": {"type": "time", "at": "7"}},
            {"name": "Fine", "design_id": SOME, "trigger": {"type": "time", "at": "07:00"}, "enabled": True},
            {"name": "List", "design_id": [], "trigger": {}},
        ]
        result = self.home.bring(packed(items, playlists, rules))
        self.assertEqual((result["items"], result["playlists"], result["rules"]), (2, 2, 1), result)
        self.assertEqual(len(result["skipped"]), 4 + 1 + 3)
        self.assertFalse(self.home.get("rules")[0]["enabled"])

    def test_parts_come_in_order(self):
        client = self.home.client
        self.assertEqual(client.post("/api/library/import").status_code, 409)
        self.assertEqual(client.put("/api/library/import?offset=5", content=b"x").status_code, 409)
        self.assertEqual(client.put("/api/library/import?offset=0", content=b"abc").json(), {"received": 3})
        self.assertEqual(client.put("/api/library/import?offset=5", content=b"x").status_code, 409)
        self.assertEqual(client.put("/api/library/import?offset=0", content=b"ab").json(), {"received": 2})
        with patch.object(library_file, "MAX_FILE", 4):
            reply = client.put("/api/library/import?offset=2", content=b"abc")
        self.assertEqual(reply.status_code, 413)
        with patch.object(library_file, "PART", 4):
            self.assertEqual(client.put("/api/library/import", content=b"abcde").status_code, 413)

    def test_the_last_file_is_gone_before_a_new_one_may_come(self):
        """The worker once said it was done and then removed the file, which could be the next one already."""
        path, unlink = self.home.data / "library-import.zip", Path.unlink
        note = [{"id": SOME, "name": "Note", "template": "text", "config": {"title": "Hi"}}]
        for end, broken in (("done", None), ("failed", RuntimeError("no"))):
            removing, go_on = threading.Event(), threading.Event()
            self.addCleanup(go_on.set)

            def held(which, missing_ok=False, removing=removing, go_on=go_on):
                if which == path:
                    removing.set()
                    go_on.wait(10)
                unlink(which, missing_ok=missing_ok)

            with (
                self.subTest(end),
                patch.object(Path, "unlink", held),
                patch.object(library_file, "bring_in", side_effect=broken, wraps=library_file.bring_in),
                patch.object(library_file, "_LOGGER") as log,
            ):
                self.assertEqual(self.home.send(packed(note)).status_code, 202)
                self.assertTrue(removing.wait(10))
                self.assertEqual(self.home.get("library/import")["state"], "working")
                reply = self.home.client.put("/api/library/import?offset=0", content=b"abc")
                self.assertEqual(reply.status_code, 409)
                self.assertIn("being added already", reply.json()["detail"])
                go_on.set()
                while (state := self.home.get("library/import"))["state"] == "working":
                    time.sleep(0.05)
                self.assertEqual(state["state"], end)
                self.assertEqual(log.exception.called, end == "failed")
                self.assertFalse(path.exists())
            self.assertEqual(self.home.bring(packed(note))["items"], 1)


if __name__ == "__main__":
    unittest.main()
