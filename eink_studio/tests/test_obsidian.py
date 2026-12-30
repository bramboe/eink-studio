"""Obsidian: a note in the vault says what a screen shows and how."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from fastapi.testclient import TestClient

from eink_studio import vault
from eink_studio.config import Settings
from eink_studio.main import create_app
from eink_studio.refresh import _refresh_dynamic_designs
from eink_studio.render.dishes import _DRAWINGS, _LOOKS, _WORDS, colours_of, kind_of
from eink_studio.render.templates import create_template

WEDNESDAY = datetime(2026, 12, 30, 12).astimezone()  # ISO week 53

MENU = """---
week: W53
---
# Week menu
| Not | This |
|--|--|
| Monday | wrong table |

## 🍽️ Meals (5 people)

| Day | Recipe | Note |
|-----|--------|------|
| Monday | [[Tomato soup]] | |
| Tuesday | [[Pie\\|Leek pie]] ([[Puff pastry]]) | guests |
| Wednesday | [[Food/Green curry]] + [[Rice]] | **start early** |
| Thursday | | |
| | | |

## Shopping
- nothing
"""
SCREEN = """---
eink: {layout}
title: Dinner
from: "Food/Menus/{{{{year}}}}-W{{{{week}}}}*"
section: Meals
columns: [Day, Recipe, Note]
show: Ingredients
header: red
---
"""


class Folder(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.data, self.share = root / "data", root / "share"
        self.root = self.share / "notes"
        self.data.mkdir()
        self.note("Food/Menus/2026-W53 (28 dec).md", MENU)
        self.note(
            "Food/Green curry.md",
            "# Green curry\n## Ingredients (4)\n- 1 onion (red), chopped\n- [x] lime\n## Method\n1. Cook\n",
        )
        self.note("Food/Rice.md", "## Ingredients\n- 300 g rice\n")
        self.note("Screens/Week.md", SCREEN.format(layout="week"))
        self.note("Screens/Today.md", SCREEN.format(layout="today"))
        (self.root / ".obsidian").mkdir()
        env = patch.dict(os.environ, {"EINK_STUDIO_VAULTS": str(self.share)})
        env.start()
        self.addCleanup(env.stop)

    def note(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def fill(self, path, moment=WEDNESDAY):
        values = vault.fill(vault.Vault(self.root), path, moment)
        return values, json.loads(values["content"])


class Reading(Folder):
    def test_week_menu(self):
        values, content = self.fill("Screens/Week.md")
        self.assertEqual(
            (values["title"], values["layout"], values["header_colour"]), ("Dinner", "week", "red")
        )
        self.assertEqual(
            content["days"],
            [["Tomato soup", ""], ["Leek pie", "guests"], ["Green curry + Rice", "start early"]]
            + [["", ""]] * 4,
        )

    def test_the_dishes_for_a_weekly_menu(self):
        notes = vault.Vault(self.root)
        menu = vault.week_menu(notes, "Screens/Week.md", WEDNESDAY)
        self.assertEqual(
            menu, {"title": "Dinner", "days": "Tomato soup\nLeek pie\nGreen curry + Rice\n—\n—\n—\n—"}
        )
        # No menu for next week yet: empty days, not the dishes of this week.
        later = vault.week_menu(notes, "Screens/Week.md", WEDNESDAY + timedelta(days=7))
        self.assertEqual(later["days"].splitlines(), ["—"] * 7)
        with self.assertRaisesRegex(vault.VaultError, "eink: week"):
            vault.week_menu(notes, "Screens/Today.md", WEDNESDAY)

    def test_today_with_the_ingredients_of_each_linked_recipe(self):
        _, content = self.fill("Screens/Today.md")
        self.assertEqual(content["today"], ["Green curry + Rice", "start early"])
        self.assertEqual(content["items"], ["1 onion, chopped", "lime", "300 g rice"])

    def test_the_poster_takes_its_drawing_and_start_from_the_recipes(self):
        screen = SCREEN.format(layout="today").replace("header: red", "design: poster\ndinner: 18:30")
        self.note("Screens/Poster.md", screen)
        self.note("Food/Green curry.md", "---\ncategorie: Curry en Dal\ntijd: 45 min\n---\n")
        self.note("Food/Rice.md", "---\ncategorie: Rijst\ntijd: 20\n---\n")
        values, content = self.fill("Screens/Poster.md")
        self.assertEqual(content["poster"], {"kind": "curry", "minutes": 45, "start": "17:45"})
        self.assertEqual((values["typeface"], values["weight"]), ("Outfit", "bold"))
        # Without properties the name decides, and there is no time to work back from.
        self.note("Food/Green curry.md", "# Green curry\n")
        self.note("Food/Rice.md", "# Rice\n")
        self.assertEqual(self.fill("Screens/Poster.md")[1]["poster"], {"kind": "curry", "minutes": None})
        self.assertNotIn("poster", self.fill("Screens/Today.md")[1])
        self.note("Screens/Poster.md", screen.replace("18:30", "late"))
        with self.assertRaisesRegex(vault.VaultError, "dinner: late"):
            self.fill("Screens/Poster.md")

    def test_cooking_times(self):
        for text, expected in {
            "45": 45,
            "± 30 minuten": 30,
            "1 hour 35": 95,
            "1u35": 95,
            "1:35": 95,
            "1 uur en 15 min": 75,
            "1,5 uur": 90,
            "2 Stunden": 120,
            "": None,
            "long": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(vault.minutes(text), expected)

    def test_every_kind_has_its_colours_and_the_note_goes_first(self):
        self.assertEqual(set(_DRAWINGS), set(_WORDS))
        self.assertEqual(set(_LOOKS), set(_WORDS))
        for kind in (*_LOOKS, None):
            for background in ("", *vault.COLOURS):
                for band in ("", *vault.COLOURS):
                    with self.subTest(kind=kind, background=background, band=band):
                        used = colours_of(kind, background, band)
                        self.assertEqual((background or used[0], band or used[1]), used)
                        if not (background and band):
                            self.assertNotEqual(*used)
        screen = SCREEN.format(layout="today")
        for look, expected in {
            "": ("yellow", "black"),
            "\nhighlight: white": ("white", "black"),
            "\nheader: red": ("yellow", "red"),
        }.items():
            self.note("Screens/Poster.md", screen.replace("header: red", "design: poster" + look))
            values, _ = self.fill("Screens/Poster.md")
            self.assertEqual((values["highlight_colour"], values["header_colour"]), expected)

    def test_every_category_has_its_drawing(self):
        for text, expected in {
            "Pasta": "pasta",
            "Rijst": "rice",
            "Curry en Dal": "curry",
            "Groente en Bonen": "beans",
            "Tofu": "tofu",
            "Wraps en Burgers": "wrap",
            "Eieren en Pannenkoeken": "egg",
            "Hartige Taarten": "pie",
            "Salade": "salad",
            "Soep": "soup",
            "Vis": "fish",
            "Desserts": "dessert",
            "Rodelinzensoep": "soup",
            "Vissoep": "soup",
            "Fish-and-chips": "fish",
            "Vegetarisch": None,
            "Leftovers": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(kind_of(text), expected)

    def test_sunday_looks_ahead_into_the_next_week(self):
        sunday = datetime(2027, 1, 3, 12).astimezone()
        self.assertEqual(self.fill("Screens/Today.md", sunday)[1]["next"], ["", ""])
        self.note("Food/Menus/2027-W01.md", MENU)
        self.assertEqual(self.fill("Screens/Today.md", sunday)[1]["next"], ["Tomato soup", ""])

    def test_a_week_without_a_note_says_so_instead_of_showing_the_last_one(self):
        # 1 January 2027 is still week 53 of 2026; the Monday after starts week 1 of 2027.
        self.assertIn("days", self.fill("Screens/Week.md", datetime(2027, 1, 1, 12).astimezone())[1])
        self.assertEqual(
            self.fill("Screens/Week.md", datetime(2027, 1, 4, 12).astimezone())[1]["missing"], "2027-W01"
        )

    def test_own_text_as_list_and_page(self):
        self.note(
            "List.md",
            "---\neink: list\n---\n- [ ] buy **milk** 🥛\n- [x] done\n- call [Sam](https://example.org)\n",
        )
        self.assertEqual([i["t"] for i in self.fill("List.md")[1]["items"]], ["buy milk", "call Sam"])
        self.note(
            "Page.md",
            "---\neink: note\n---\n# Hi\nTwo\nlines\n\n```dataview\nTABLE x\n```\n- one\n\n|a|b|\n|-|-|\n|1|2|\n",
        )
        self.assertEqual(
            [(b["k"], b["t"]) for b in self.fill("Page.md")[1]["blocks"]],
            [("h", "Hi"), ("p", "Two lines"), ("li", "one"), ("li", "1 · 2")],
        )

    def test_days_as_headings_or_lines(self):
        body = "- Maandag: soep\n- **dinsdag**: taart\n## 2026-12-30\nrijst\n## 2026-12-23\noud\n"
        days = vault.week(body, None, WEDNESDAY)
        self.assertEqual([d[0] for d in days[:4]], ["soep", "taart", "rijst", ""])

    def test_a_mistake_in_the_note_is_explained(self):
        for change, message in (
            ("header: purple", "header: purple"),
            ("section: Lunch", "no heading “Lunch”"),
            ("columns: [Day, Chef]", "no column “Chef”"),
            ("eink: poster", "eink: poster"),
        ):
            key = change.split(":")[0]
            lines = [
                change if x.startswith(key + ":") else x for x in SCREEN.format(layout="week").splitlines()
            ]
            self.note("Wrong.md", "\n".join(lines))
            with self.subTest(change), self.assertRaisesRegex(vault.VaultError, message):
                self.fill("Wrong.md")

    def test_nothing_outside_the_vault_is_read(self):
        secret = self.share / "secret.md"
        secret.write_text("---\neink: note\n---\nsecret", encoding="utf-8")
        (self.root / "link.md").symlink_to(secret)
        self.note(".trash/Old.md", "---\neink: note\n---\n")
        opened = vault.Vault(self.root)
        self.assertEqual({s["path"] for s in opened.screens()}, {"Screens/Week.md", "Screens/Today.md"})
        self.assertIsNone(opened.find("../secret"))
        for path in ("../secret.md", "link.md", str(secret)):
            with self.subTest(path), self.assertRaises(vault.VaultError):
                vault.fill(opened, path, WEDNESDAY)
        for folder in ("/etc", str(self.share / ".."), str(self.data), ""):
            with self.subTest(folder), self.assertRaises(vault.VaultError):
                vault.connect(self.data, {"folder": folder})

    def test_every_layout_draws_in_every_shape(self):
        self.note("Empty.md", "---\neink: note\n---\n")
        self.note(
            "Long.md", "---\neink: list\n---\n" + "- a rather long line that has to wrap somewhere\n" * 60
        )
        for path in ("Screens/Week.md", "Screens/Today.md", "Empty.md", "Long.md"):
            values, _ = self.fill(path)
            for shape in ({}, {"portrait": True}, {"layout": (200, 300)}, {"layout": (400, 150)}):
                with self.subTest(path, **shape):
                    image = create_template("obsidian", values, **shape)
                    self.assertGreater(len(image.getcolors(1 << 20)), 1)
        create_template("obsidian", {})

    def test_the_name_on_a_poster_stays_inside_its_band(self):
        long = "Stew of roasted tomatoes and white beans with a very long name that never seems to end at all"
        for dish in ("Soup", "Fish and chips", long, "W" * 60, ""):
            for kind in (*_DRAWINGS, None):
                content = {"today": [dish, "start early"], "poster": {"kind": kind, "start": "17:45"}}
                values = {
                    "layout": "today",
                    "title": "Tonight",
                    "typeface": "Outfit",
                    "weight": "bold",
                    "header_colour": "black",
                    "highlight_colour": "yellow",
                    "content": json.dumps(content),
                }
                for shape in ({}, {"portrait": True}, {"layout": (200, 300)}, {"layout": (400, 150)}):
                    with self.subTest(dish=dish, kind=kind, **shape):
                        image = create_template("obsidian", values, **shape)
                        width, height = image.size
                        band = image.crop((0, height - max(40, round(height * 0.29)) + 1, width, height))
                        left, top, right, bottom = band.getbbox()  # what is not black: the name
                        self.assertGreaterEqual(left, 6)
                        self.assertGreater(top, 0)
                        self.assertLessEqual(right, width - 6)
                        self.assertLess(bottom, band.height)


class App(Folder):
    def setUp(self):
        super().setUp()
        self.settings = Settings(
            data_dir=self.data,
            log_level="error",
            install_integration=False,
            supervisor_token=None,
            ha_config_dir=None,
        )
        installer = patch("eink_studio.main.ensure_integration")
        installer.start()
        self.addCleanup(installer.stop)
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def connect(self, folder=None):
        return self.client.post("/api/sources/obsidian/connect", json={"folder": folder or str(self.root)})

    def browse(self, folder):
        return self.client.get("/api/sources/obsidian/browse", params={"folder": folder}).json()

    def test_the_copy_follows_the_source_and_survives_without_it(self):
        self.note("Gone/Old.md", "old")
        (self.root / "link.md").symlink_to(self.data / "obsidian.json")
        self.note("Long.md", "x" * (vault.MAX_NOTE + 1))
        self.connect()
        copy = self.data / "obsidian"

        def copied():
            return {str(p.relative_to(copy)) for p in copy.rglob("*") if p.is_file()}

        self.assertIn("Gone/Old.md", copied())
        self.assertFalse({"link.md", "Long.md"} & copied())
        kept = (copy / "Food/Rice.md").stat().st_ino
        (self.root / "Gone/Old.md").unlink()
        self.note("Food/Green curry.md", "changed")
        self.note("New.md", "new")
        self.client.post("/api/sources/obsidian/sync")
        self.assertFalse((copy / "Gone").exists())
        self.assertEqual((copy / "Food/Green curry.md").read_text(), "changed")
        self.assertEqual((copy / "Food/Rice.md").stat().st_ino, kept)  # not copied again
        self.assertIn("New.md", copied())
        before = copied()
        # A network folder that is away: missing, or there but empty. Neither may empty the copy.
        self.root.rename(self.share / "away")
        for step in (lambda: None, self.root.mkdir):
            step()
            found = self.client.post("/api/sources/obsidian/sync").json()
            self.assertIn("cannot be read", found["error"])
            self.assertEqual(copied(), before)
            self.assertEqual(len(self.client.get("/api/sources/obsidian/screens").json()), 2)
        self.root.rmdir()
        (self.share / "away").rename(self.root)
        self.assertIsNone(self.client.post("/api/sources/obsidian/sync").json()["error"])
        self.client.delete("/api/sources/obsidian")
        self.assertFalse(copy.exists())
        self.assertTrue((self.root / "New.md").exists())

    def test_looks_again_after_five_minutes(self):
        self.connect()
        now = datetime.now().astimezone()
        with patch("eink_studio.vault.sync") as looked:
            vault.sync_if_due(self.data, now + timedelta(minutes=4))
            looked.assert_not_called()
            vault.sync_if_due(self.data, now + timedelta(minutes=6))
            looked.assert_called_once()

    def test_connect_and_disconnect(self):
        self.assertEqual(self.browse("")["folders"], [str(self.share)])
        start = self.browse(str(self.share))
        self.assertEqual((start["folders"], start["vault"], start["parent"]), ([str(self.root)], False, None))
        self.assertTrue(self.browse(str(self.root))["vault"])
        self.assertEqual(self.client.get("/api/sources/obsidian/browse?folder=/etc").status_code, 422)
        self.assertEqual(self.client.get("/api/sources/obsidian/screens").status_code, 409)
        self.assertEqual(self.connect().json()["notes"], 5)
        self.assertEqual(len(self.client.get("/api/sources/obsidian/screens").json()), 2)
        (self.share / "empty").mkdir()
        self.assertEqual(self.connect(str(self.share / "empty")).status_code, 422)
        self.assertEqual(self.client.get("/api/sources/obsidian/status").json()["folder"], str(self.root))
        self.assertEqual(self.client.delete("/api/sources/obsidian").status_code, 204)
        self.assertFalse(self.client.get("/api/sources/obsidian/status").json()["connected"])

    def test_examples_work_as_they_are(self):
        for example in self.client.get("/api/sources/obsidian/examples").json():
            with self.subTest(example["id"]):
                self.note("Example.md", example["text"])
                layout = "today" if example["id"] == "poster" else example["id"]
                self.assertEqual(self.fill("Example.md")[0]["layout"], layout)

    def test_item_follows_the_note(self):
        self.connect()
        refresh = {"enabled": True, "interval_minutes": 15, "obsidian": "Screens/Week.md"}
        filled = self.client.post(
            "/api/home-assistant/fill",
            json={
                "template_id": "obsidian",
                "values": {"obsidian_note": "Screens/Week.md"},
                "refresh": refresh,
            },
        )
        self.assertEqual(filled.status_code, 200, filled.text)
        made = self.client.post(
            "/api/designs/template",
            data={
                "name": "Dinner",
                "template_id": "obsidian",
                "values": json.dumps(filled.json()),
                "source_refresh": json.dumps(refresh),
            },
        )
        self.assertEqual(made.status_code, 201, made.text)
        path = self.data / "designs" / made.json()["id"] / "design.json"

        def after(minutes):
            asyncio.run(
                _refresh_dynamic_designs(
                    self.settings,
                    datetime.fromtimestamp(datetime.now().timestamp() + minutes * 60).astimezone(),
                )
            )
            return json.loads(path.read_text())

        self.note("Screens/Week.md", "---\neink: list\ntitle: Now a list\nheader: yellow\n---\n- one\n")
        vault.sync(self.data)
        item = after(20)
        self.assertEqual(
            (item["config"]["title"], item["config"]["layout"], item["config"]["header_colour"]),
            ("Now a list", "list", "yellow"),
        )
        # The source is away: the copy still works. Without a copy the last content stays, and the item says why.
        self.root.rename(self.share / "away")
        vault.sync(self.data)
        self.assertIsNone(after(40)["source_refresh_error"])
        shutil.rmtree(self.data / "obsidian")
        item = after(60)
        self.assertEqual(item["config"]["title"], "Now a list")
        self.assertIn("cannot be read", item["source_refresh_error"])

    def test_a_weekly_menu_keeps_its_own_look_and_title(self):
        self.connect()
        refresh = {"enabled": True, "interval_minutes": 15, "obsidian": "Screens/Week.md"}
        mine = {"title": "We eat", "source": "Obsidian", "header_colour": "yellow", "days": "Old"}
        for picked, title in ((True, "Dinner"), (False, "We eat")):
            filled = self.client.post(
                "/api/home-assistant/fill",
                json={"template_id": "weekly_menu", "values": mine, "refresh": refresh, "picked": picked},
            )
            self.assertEqual(filled.status_code, 200, filled.text)
            values = filled.json()
            self.assertEqual((values["title"], values["header_colour"]), (title, "yellow"))
            self.assertEqual(len(values["days"].splitlines()), 7)
            self.assertNotIn("content", values)
        made = self.client.post(
            "/api/designs/template",
            data={
                "name": "Dinner",
                "template_id": "weekly_menu",
                "values": json.dumps(values),
                "source_refresh": json.dumps(refresh),
            },
        )
        self.assertEqual(made.status_code, 201, made.text)
        self.assertEqual(made.json()["source_refresh"]["obsidian"], "Screens/Week.md")

    def test_only_an_obsidian_item_or_weekly_menu_reads_a_note(self):
        response = self.client.post(
            "/api/home-assistant/fill",
            json={"template_id": "text", "values": {}, "refresh": {"obsidian": "Screens/Week.md"}},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
