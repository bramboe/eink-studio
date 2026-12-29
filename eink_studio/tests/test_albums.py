"""iCloud shared albums: reading both kinds, and the photo item that moves on by itself. Nothing here calls Apple."""

from __future__ import annotations

import asyncio
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from eink_studio import icloud  # noqa: E402
from eink_studio.albums import choose, refresh_albums  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.icloud import AlbumError, Photo  # noqa: E402
from eink_studio.main import create_app  # noqa: E402

KEY = "08cAbCdEfGhIjKlMnOp-QrS_t"
LINK = f"https://photos.icloud.com/shared/album/{KEY}"
OLD_KEY = "B2R5MbK9V8BScyX"
OLD_LINK = f"https://www.icloud.com/sharedalbum/#{OLD_KEY}"
TOKEN = "secret-token"
COLOURS = {"a": "red", "b": "yellow", "c": "black", "d": "white"}


def picture(colour: str) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (800, 600), colour).save(out, "JPEG")
    return out.getvalue()


def copies(name: str, checksum: str, kind: str = "public.jpeg", side: int = 2048) -> dict:
    url = f"https://cvws.icloud-content.com/B/{checksum}/${{f}}?e=1"
    return {
        f"res{name}Res": {"value": {"fileChecksum": checksum, "size": 1000, "downloadURL": url}},
        f"res{name}FileType": {"value": kind},
        f"res{name}Width": {"value": side},
        f"res{name}Height": {"value": side * 3 // 4},
    }


def asset(name: str, added: int, extra: dict | None = None, **fields) -> dict:
    values = {"masterRef": {"value": {"recordName": "m-" + name}}, "addedDate": {"value": added}}
    values |= {key: {"value": value} for key, value in fields.items()}
    return {"recordName": name, "recordType": "CPLAsset", "fields": values | (extra or {})}


def master(name: str, *parts: dict) -> dict:
    fields = {key: value for part in parts for key, value in part.items()}
    return {"recordName": "m-" + name, "recordType": "CPLMaster", "fields": fields}


class FakeApple:
    """Answers like iCloud does, and remembers what it was asked."""

    def __init__(self, names="abc"):
        self.names, self.calls, self.down, self.resolve = list(names), [], None, {}
        self.records = None

    def album(self) -> list[dict]:
        if self.records is not None:
            return self.records
        rows = []
        for number, name in enumerate(self.names):
            rows += [asset(name, 100 + number), master(name, copies("JPEGMed", name))]
        return rows

    def __call__(self, url, payload, limit):
        self.calls.append((url, payload))
        if self.down:
            raise self.down
        if url.endswith("records/resolve?remapEnums=true"):
            result = {
                "zoneID": {"zoneName": "SharedCollection-1", "ownerRecordName": "_x"},
                "share": {"fields": {"cloudkit.title": {"value": "Holiday"}}},
                "anonymousPublicAccess": {
                    "token": TOKEN,
                    "databasePartition": "https://p71-ckdatabasews.icloud.com:443",
                },
            }
            return json.dumps({"results": [{**result, **self.resolve}]}).encode()
        if "/records/query?" in url:
            rows, at = self.album(), int(payload.get("continuationMarker") or 0)
            page = {"records": rows[at : at + 2]}
            if at + 2 < len(rows):
                page["continuationMarker"] = str(at + 2)
            return json.dumps(page).encode()
        name = url.split("/B/")[1].split("/")[0]
        return picture(COLOURS[name]) if name in COLOURS else b"not a picture"


class LinkTests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(icloud.parse_link(f" {LINK}/?x=1 "), ("new", KEY))
        self.assertEqual(icloud.parse_link(LINK.removeprefix("https://")), ("new", KEY))
        self.assertEqual(icloud.parse_link(OLD_LINK), ("old", OLD_KEY))
        self.assertEqual(
            icloud.parse_link(f"https://www.icloud.com/sharedalbum/nl-nl/#{OLD_KEY};x"), ("old", OLD_KEY)
        )
        bad = (
            None,
            "",
            KEY,
            "http://photos.icloud.com/shared/album/" + KEY,
            "https://photos.icloud.com.evil.example/shared/album/" + KEY,
            "https://evil.example/shared/album/" + KEY,
            "https://photos.icloud.com/shared/album/../../" + KEY,
            "https://www.icloud.com/photos/#" + OLD_KEY,
            "https://[bad",
        )
        for link in bad:
            with self.subTest(link=link), self.assertRaises(AlbumError):
                icloud.parse_link(link)


class ReadTests(unittest.TestCase):
    def read(self, apple, link=LINK):
        with patch.object(icloud, "_read", apple):
            return icloud.read_album(link)

    def test_new_album_in_pages(self):
        apple = FakeApple()
        album = self.read(apple)
        self.assertEqual((album.title, [p.key for p in album.photos]), ("Holiday", ["a:a", "b:b", "c:c"]))
        self.assertEqual(album.photos[0].url, "https://cvws.icloud-content.com/B/a/photo.jpg?e=1")
        self.assertEqual(apple.calls[0][1], {"shortGUIDs": [{"value": KEY}]})
        queries = [url for url, _ in apple.calls if "/records/query?" in url]
        self.assertEqual(len(queries), 3)
        self.assertTrue(queries[0].startswith("https://p71-ckdatabasews.icloud.com:443/database/1/"))

    def test_which_copy_of_a_photo(self):
        apple = FakeApple()
        apple.records = [
            asset("edited", 1, copies("JPEGFull", "edit")),
            master("edited", copies("JPEGMed", "plain")),
            asset("video", 2, duration=12),
            master("video", copies("JPEGMed", "v")),
            asset("heic", 3, copies("Original", "h", "public.heic", 6000)),
            master("heic", copies("JPEGMed", "m"), copies("JPEGThumb", "t", side=300)),
            asset("large", 4),
            master("large", copies("JPEGMed", "right"), copies("Original", "huge", side=6000)),
            asset("only-heic", 5),
            master("only-heic", copies("Original", "h", "public.heic")),
        ]
        self.assertEqual([p.key for p in self.read(apple).photos], ["edited:edit", "heic:m", "large:right"])

    def test_albums_that_are_not_open(self):
        cases = (
            ({"requireAppleLogin": True, "anonymousPublicAccess": None}, icloud.NOT_OPEN),
            ({"anonymousPublicAccess": None}, icloud.NOT_OPEN),
            ({"serverErrorCode": "NOT_FOUND", "zoneID": None, "anonymousPublicAccess": None}, icloud.GONE),
        )
        for answer, message in cases:
            apple = FakeApple()
            apple.resolve = answer
            with self.subTest(answer=answer), self.assertRaises(AlbumError) as caught:
                self.read(apple)
            self.assertEqual(str(caught.exception), message)
        with self.assertRaises(AlbumError):
            self.read(FakeApple(""))

    def test_only_apple_is_asked(self):
        apple = FakeApple()
        access = {"token": TOKEN, "databasePartition": "https://p1-ckdatabasews.icloud.com.evil.example"}
        apple.resolve = {"anonymousPublicAccess": access}
        with self.assertRaises(AlbumError):
            self.read(apple)
        self.assertEqual(len(apple.calls), 1)
        for url in ("http://cvws.icloud-content.com/x", "https://evil.example/x", "https://192.168.1.1/x"):
            with self.subTest(url=url), patch.object(icloud, "_read") as read:
                with self.assertRaises(AlbumError):
                    icloud.fetch_photo(LINK, icloud.Album("x"), Photo("a", 0, url))
                read.assert_not_called()

    def test_errors_never_hold_the_link(self):
        for problem in (HTTPError(LINK + TOKEN, 500, "x", None, None), URLError(LINK), TimeoutError(LINK)):
            apple = FakeApple()
            apple.down = problem
            with self.subTest(problem=problem), self.assertRaises(AlbumError) as caught:
                self.read(apple)
            self.assertNotIn(KEY, str(caught.exception))
            self.assertNotIn(TOKEN, str(caught.exception))

    def test_older_album(self):
        calls = []

        def apple(url, payload, limit):
            calls.append(url)
            if url.startswith("https://p23-"):
                headers = Message()
                headers["X-Apple-MMe-Host"] = "p151-sharedstreams.icloud.com"
                raise HTTPError(url, 330, "moved", headers, None)
            if url.endswith("webstream"):
                sizes = {
                    "342": {"checksum": "small", "fileSize": "10", "width": "342", "height": "256"},
                    "2049": {"checksum": "big", "fileSize": "99", "width": "2049", "height": "1537"},
                }
                photos = [
                    {"photoGuid": "G2", "dateCreated": "2026-02-01", "derivatives": sizes},
                    {"photoGuid": "G1", "dateCreated": "2026-01-01", "derivatives": sizes},
                    {"photoGuid": "V", "mediaAssetType": "video", "derivatives": sizes},
                ]
                return json.dumps({"streamName": "Old one", "photos": photos}).encode()
            if url.endswith("webasseturls"):
                self.assertEqual(payload, {"photoGuids": ["G1"]})
                item = {"url_location": "cvws.icloud-content.com", "url_path": "/S/big.jpg?e=1"}
                return json.dumps({"items": {"big": item}}).encode()
            return b"photo"

        with patch.object(icloud, "_read", apple):
            album = icloud.read_album(OLD_LINK)
            self.assertEqual((album.title, [p.key for p in album.photos]), ("Old one", ["G1", "G2"]))
            self.assertEqual(icloud.fetch_photo(OLD_LINK, album, album.photos[0]), b"photo")
        self.assertEqual(calls[-1], "https://cvws.icloud-content.com/S/big.jpg?e=1")


class OrderTests(unittest.TestCase):
    def test_orders(self):
        photos = [Photo("a", 3), Photo("b", 9), Photo("c", 5)]
        self.assertEqual(choose(photos, "newest", None, []).key, "b")
        self.assertEqual(choose(photos, "in_order", None, []).key, "a")
        self.assertEqual(choose(photos, "in_order", "a", []).key, "b")
        self.assertEqual(choose(photos, "in_order", "c", []).key, "a")
        self.assertEqual(choose(photos, "in_order", "deleted", []).key, "a")
        self.assertEqual(choose(photos, "shuffle", "a", ["a", "b"]).key, "c")
        self.assertNotEqual(choose(photos, "shuffle", "a", ["a", "b", "c"]).key, "a")
        self.assertEqual(choose(photos[:1], "shuffle", "a", ["a"]).key, "a")
        self.assertEqual(choose(photos, "shuffle_per_screen", "a", ["b"], {"c"}).key, "b")
        self.assertEqual(choose(photos, "shuffle_per_screen", "a", ["b"], {"b", "c"}).key, "c")


class ItemTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(
            data_dir=Path(folder.name),
            log_level="info",
            install_integration=False,
            ha_config_dir=None,
            supervisor_token=None,
        )
        self.client = TestClient(create_app(self.settings))
        self.apple = FakeApple()
        patcher = patch.object(icloud, "_read", self.apple)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, **payload):
        body = {"link": LINK, "order": "in_order", "interval_minutes": 60, **payload}
        return self.client.post("/api/albums", json=body)

    def folder(self, item) -> Path:
        return self.settings.data_dir / "designs" / item["id"]

    def colour(self, item) -> tuple:
        return Image.open(self.folder(item) / "original.png").convert("RGB").getpixel((400, 300))

    def refresh(self, **later):
        asyncio.run(refresh_albums(self.settings, datetime.now().astimezone() + timedelta(**later)))

    def read(self, item) -> dict:
        return self.client.get(f"/api/designs/{item['id']}").json()

    def test_photos_take_turns_on_the_screen(self):
        reply = self.add()
        self.assertEqual(reply.status_code, 201, reply.text)
        item = reply.json()
        self.assertEqual((item["name"], item["type"], item["template"]), ("Holiday", "photo", "photo"))
        self.assertEqual(item["album"]["count"], 3)
        self.assertGreater(self.colour(item)[0], 200)
        assignment = {"type": "item", "item_id": item["id"]}
        sent = {"device_ids": ["simulator"], "assignment": assignment}
        self.assertEqual(self.client.post("/api/devices/assign", json=sent).status_code, 200)
        first = self.client.get("/api/devices/simulator/frame").content
        framing = {"crop": {"landscape": {"cx": 0.4, "cy": 0.5, "zoom": 2}}, "mat": {"colour": "white"}}
        changed = self.client.put(f"/api/designs/{item['id']}", json=framing)
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["album"], item["album"])

        calls = len(self.apple.calls)
        self.refresh(minutes=30)
        self.assertEqual(len(self.apple.calls), calls)  # not yet
        self.refresh(minutes=61)
        saved = self.read(item)
        self.assertGreater(self.colour(item)[1], 200)  # the yellow one
        self.assertNotIn("crop", saved)
        self.assertEqual(saved["mat"]["colour"], "white")
        self.assertNotEqual(self.client.get("/api/devices/simulator/frame").content, first)

    def test_the_link_stays_private(self):
        item = self.add().json()
        self.assertEqual((self.folder(item) / "album.json").stat().st_mode & 0o777, 0o600)
        for path in ("/api/designs", f"/api/designs/{item['id']}"):
            self.assertNotIn(KEY, self.client.get(path).text)
        copy = self.client.post(f"/api/designs/{item['id']}/duplicate").json()
        self.assertEqual(self.client.post(f"/api/albums/{copy['id']}/next").status_code, 200)

    def test_without_icloud_the_photo_stays(self):
        item = self.add().json()
        before = (self.folder(item) / "frame.bin").read_bytes()
        self.apple.down = URLError("no route")
        with self.assertLogs("eink_studio.albums", "WARNING") as log:
            self.refresh(minutes=61)
        self.assertNotIn(KEY, "".join(log.output))
        saved = self.read(item)
        self.assertEqual(saved["source_refresh_error"], "iCloud cannot be reached")
        self.assertEqual((self.folder(item) / "frame.bin").read_bytes(), before)
        self.apple.down = None
        self.refresh(minutes=63)
        self.assertIsNone(self.read(item)["source_refresh_error"])
        self.assertNotEqual((self.folder(item) / "frame.bin").read_bytes(), before)

    def test_newest_waits_for_a_new_photo(self):
        item = self.add(order="newest").json()
        self.refresh(minutes=61)
        self.assertEqual(self.read(item)["updated_at"], item["updated_at"])  # the screen does not blink
        self.apple.names.append("d")
        self.refresh(minutes=122)
        self.assertGreater(min(self.colour(item)), 200)
        self.assertEqual(self.read(item)["album"]["count"], 4)

    def test_a_photo_that_cannot_be_read_is_passed_over(self):
        self.apple.names = ["a", "broken", "c"]
        item = self.add().json()
        self.refresh(minutes=61)
        self.assertLess(max(self.colour(item)), 60)
        self.apple.names = ["broken"]
        reply = self.client.post(f"/api/albums/{item['id']}/next")
        self.assertEqual(
            (reply.status_code, reply.json()["detail"]), (502, "A photo in this album could not be read")
        )

    def test_each_screen_its_own_photo(self):
        screens = ["simulator", "simulator-white", "simulator-red"]
        self.apple.names = list("abcd")
        item = self.add(order="shuffle_per_screen").json()
        self.client.get("/api/devices")  # makes the simulated screens
        playlist = {"name": "All", "design_ids": [item["id"]], "interval_seconds": 3600}
        made = self.client.post("/api/playlists", json={**playlist, "target_device_ids": screens[1:]})
        self.assertEqual(made.status_code, 201, made.text)
        assignment = {"type": "item", "item_id": item["id"]}
        self.client.post("/api/devices/assign", json={"device_ids": screens[:1], "assignment": assignment})

        def photos() -> list:
            root = self.folder(item) / "screens"
            return [
                Image.open(root / key / "original.png").convert("RGB").getpixel((400, 300)) for key in screens
            ]

        def shown(key: str) -> bytes:
            return self.client.get(f"/api/devices/{key}/frame").content

        shared = shown("simulator")
        self.refresh(minutes=1)  # long before the next photo, but these screens have none of their own yet
        first = photos()
        self.assertEqual(len(set(first)), 3)
        self.assertEqual(self.read(item)["updated_at"], item["updated_at"])
        calls = len(self.apple.calls)
        self.refresh(minutes=2)
        self.assertEqual(len(self.apple.calls), calls)
        own = shown("simulator")
        self.refresh(minutes=61)
        second = photos()
        self.assertEqual(len(set(second)), 3)
        self.assertTrue(all(old != new for old, new in zip(first, second)))
        self.assertNotEqual(shown("simulator"), own)

        # A portrait screen draws its own photo too, and an edit keeps the photo.
        body = self.client.get("/api/devices/simulator/settings").json()
        self.client.put("/api/devices/simulator/settings", json={**body, "orientation": "portrait"})
        self.client.put(f"/api/designs/{item['id']}", json={"mat": {"colour": "red"}})
        self.assertEqual(photos(), second)

        # Back to one photo for all.
        body = {"order": "shuffle", "interval_minutes": 60}
        self.assertEqual(self.client.put(f"/api/albums/{item['id']}", json=body).status_code, 200)
        self.assertFalse((self.folder(item) / "screens").exists())
        self.assertTrue(shared)

    def test_one_photo_for_several_screens(self):
        self.apple.names = ["a"]
        item = self.add(order="shuffle_per_screen").json()
        body = {"device_ids": ["simulator", "simulator-red"], "assignment": None}
        body["assignment"] = {"type": "item", "item_id": item["id"]}
        self.client.post("/api/devices/assign", json=body)
        self.refresh(minutes=1)
        calls = len(self.apple.calls)
        self.refresh(minutes=2)
        self.assertEqual(len(self.apple.calls), calls)
        other = self.client.post(f"/api/designs/{item['id']}/duplicate").json()
        self.client.put(f"/api/albums/{other['id']}", json={"order": "shuffle", "interval_minutes": 60})
        body["assignment"] = {"type": "item", "item_id": other["id"]}
        self.client.post("/api/devices/assign", json=body)
        self.refresh(minutes=61)
        self.assertEqual(list((self.folder(item) / "screens").iterdir()), [])

    def test_another_album(self):
        item = self.add().json()
        other = LINK.replace("08c", "09d")
        body = {"order": "in_order", "interval_minutes": 180}
        self.apple.down = URLError("no route")
        reply = self.client.put(f"/api/albums/{item['id']}", json={**body, "link": other})
        self.assertEqual((reply.status_code, self.read(item)), (422, item))
        self.apple.down, self.apple.names = None, ["d", "c"]
        self.apple.resolve = {"share": {"fields": {"cloudkit.title": {"value": "Garden"}}}}
        reply = self.client.put(f"/api/albums/{item['id']}", json={**body, "link": f" {other} "})
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertNotIn("09d", reply.text)
        saved = self.read(item)
        self.assertEqual((saved["id"], saved["name"], saved["album"]["count"]), (item["id"], "Garden", 2))
        self.assertEqual(saved["album"]["interval_minutes"], 180)
        self.assertGreater(min(self.colour(item)), 200)
        self.assertEqual(json.loads((self.folder(item) / "album.json").read_text())["link"], other)
        # The same link again starts nothing anew, and a name you gave stays.
        calls = len(self.apple.calls)
        self.client.put(f"/api/albums/{item['id']}", json={**body, "link": other})
        self.assertEqual(len(self.apple.calls), calls)
        self.client.put(f"/api/designs/{item['id']}", json={"name": "Mine"})
        self.client.put(f"/api/albums/{item['id']}", json={**body, "link": LINK})
        self.assertEqual(self.read(item)["name"], "Mine")
        for bad in ("x", 5):
            reply = self.client.put(f"/api/albums/{item['id']}", json={**body, "link": bad})
            self.assertEqual(reply.status_code, 422)

    def test_choices(self):
        item = self.add().json()
        reply = self.client.put(
            f"/api/albums/{item['id']}", json={"order": "shuffle", "interval_minutes": 1440}
        )
        self.assertEqual(reply.json()["album"]["order"], "shuffle")
        for bad in ({"order": "x"}, {"interval_minutes": 1}, {"interval_minutes": True}, {"link": "x"}):
            self.assertEqual(self.add(**bad).status_code, 422, bad)
        body = {"order": "shuffle", "interval_minutes": 60}
        self.assertEqual(self.client.put("/api/albums/" + "0" * 32, json=body).status_code, 404)


if __name__ == "__main__":
    unittest.main()
