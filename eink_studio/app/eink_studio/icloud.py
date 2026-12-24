"""Read an iCloud shared album that is open to anyone with the link. No Apple Account, and nothing is changed.

Apple has two kinds of album. Those made or upgraded in iOS 27 have a link on photos.icloud.com and live in
CloudKit; older ones, with "Public Website" on, have a link on www.icloud.com and their own service. Apple
documents neither: this asks what the album's own web page asks.

The link opens the album, so it never appears in an error or in the log."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_ANSWER = 20 * 1024 * 1024
MAX_PHOTO = 20 * 1024 * 1024
MAX_PAGES = 100
PAGE = 200
# Big enough for the largest panel; Apple also offers smaller copies and the original.
ENOUGH = 1600

_CONTAINER = "com.apple.photos.cloud"
_CLOUDKIT = "https://ckdatabasews.icloud.com"
_PARTITION = re.compile(r"https://p\d{1,4}-ckdatabasews\.icloud\.com(?:\.cn)?(?::443)?/?")
_STREAMS = re.compile(r"p\d{1,4}-sharedstreams\.icloud\.com(?:\.cn)?")
_PHOTO_HOSTS = (".icloud-content.com", ".icloud-content.com.cn", ".icloud.com", ".icloud.com.cn")
_PICTURES = {"public.jpeg": "jpg", "public.png": "png"}
_COPIES = ("JPEGThumb", "JPEGMed", "JPEGLarge", "JPEGFull", "Original")

NOT_A_LINK = (
    "Paste the link of a shared album. It starts with photos.icloud.com/shared/album or "
    "www.icloud.com/sharedalbum"
)
NOT_OPEN = "This album is only for invited people. In Photos, set the album's sharing to Anyone with the Link"
GONE = "Apple does not know this album link (anymore). Copy the link again from Photos"
UNEXPECTED = "Apple gave an answer the app does not understand"


class AlbumError(Exception):
    """Something the user can read; it never holds the link."""


@dataclass
class Photo:
    key: str  # changes when the photo is edited
    added: int = 0
    url: str = ""
    checksum: str = ""


@dataclass
class Album:
    title: str
    photos: list[Photo] = field(default_factory=list)  # oldest first
    host: str = ""  # only for the older kind


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(_NoRedirect())


def _read(url: str, payload: dict | None, limit: int) -> bytes:
    headers = {"Origin": "https://photos.icloud.com", "User-Agent": "Mozilla/5.0"}
    data = None
    if payload is not None:
        data, headers["Content-Type"] = json.dumps(payload).encode(), "text/plain"
    with _OPENER.open(Request(url, data=data, headers=headers), timeout=20) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise AlbumError("Apple sent more than the app can handle")
    return body


def _ask(url: str, payload: dict) -> dict:
    try:
        answer = json.loads(_read(url, payload, MAX_ANSWER))
    except HTTPError as err:
        if err.code in (401, 403):
            raise AlbumError(NOT_OPEN) from err
        if err.code in (400, 404, 410):
            raise AlbumError(GONE) from err
        raise AlbumError(f"Apple answered with an error ({err.code})") from err
    except (URLError, TimeoutError, OSError) as err:
        raise AlbumError("iCloud cannot be reached") from err
    except ValueError as err:
        raise AlbumError(UNEXPECTED) from err
    if not isinstance(answer, dict):
        raise AlbumError(UNEXPECTED)
    return answer


def parse_link(link: object) -> tuple[str, str]:
    """('new' or 'old', the album's key) for a shared album link; else AlbumError."""
    if not isinstance(link, str) or len(link) > 500:
        raise AlbumError(NOT_A_LINK)
    link = link.strip()
    try:
        parts = urlsplit(link if "://" in link else "https://" + link)
        host = parts.hostname
    except ValueError as err:
        raise AlbumError(NOT_A_LINK) from err
    if parts.scheme == "https" and host == "photos.icloud.com":
        found = re.fullmatch(r"/shared/album/([A-Za-z0-9_-]{16,64})/?", parts.path)
        if found:
            return "new", found[1]
    if parts.scheme == "https" and host in ("www.icloud.com", "icloud.com", "share.icloud.com"):
        found = re.match(r"([A-Za-z0-9]{8,40})(?:;|$)", parts.fragment)
        if parts.path.startswith("/sharedalbum") and found:
            return "old", found[1]
    raise AlbumError(NOT_A_LINK)


def read_album(link: str) -> Album:
    """The album's title and its photos, without videos."""
    kind, key = parse_link(link)
    try:
        album = _read_new(key) if kind == "new" else _read_old(key)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as err:
        raise AlbumError(UNEXPECTED) from err
    if not album.photos:
        raise AlbumError("There are no photos in this album yet")
    return album


def fetch_photo(link: str, album: Album, photo: Photo) -> bytes:
    url = photo.url
    if not url:
        _, key = parse_link(link)
        answer = _ask(f"https://{album.host}/{key}/sharedstreams/webasseturls", {"photoGuids": [photo.key]})
        item = (answer.get("items") or {}).get(photo.checksum)
        if not isinstance(item, dict):
            raise AlbumError("Apple did not say where this photo is")
        url = f"https://{item.get('url_location')}{item.get('url_path')}"
    parts = urlsplit(url)
    # The address comes from an answer: only ever fetch from Apple.
    if parts.scheme != "https" or not (parts.hostname or "").endswith(_PHOTO_HOSTS):
        raise AlbumError(UNEXPECTED)
    try:
        return _read(url, None, MAX_PHOTO)
    except HTTPError as err:
        raise AlbumError(f"A photo could not be downloaded ({err.code})") from err
    except (URLError, TimeoutError, OSError) as err:
        raise AlbumError("iCloud cannot be reached") from err


# ---------- albums of iOS 27 and later ----------
def _value(fields: dict, name: str):
    item = fields.get(name)
    return item.get("value") if isinstance(item, dict) else None


def _read_new(key: str) -> Album:
    answer = _ask(
        f"{_CLOUDKIT}/database/1/{_CONTAINER}/production/public/records/resolve?remapEnums=true",
        {"shortGUIDs": [{"value": key}]},
    )
    result = answer["results"][0]
    access = result.get("anonymousPublicAccess") or {}
    if result.get("requireAppleLogin") or (result.get("zoneID") and not access.get("token")):
        raise AlbumError(NOT_OPEN)
    if result.get("serverErrorCode"):
        code = str(result["serverErrorCode"])
        raise AlbumError(GONE if code == "NOT_FOUND" else f"Apple refused the album ({code[:40]})")
    partition = str(access.get("databasePartition") or "")
    if not _PARTITION.fullmatch(partition):
        raise AlbumError(UNEXPECTED)
    query = urlencode({"remapEnums": "true", "publicAccessAuthToken": access["token"]})
    url = f"{partition.rstrip('/')}/database/1/{_CONTAINER}/production/shared/records/query?{query}"
    direction = {"value": "ASCENDING", "type": "STRING"}
    payload = {
        "query": {
            "recordType": "CPLAssetAndMasterByAssetDateWithoutHiddenOrDeleted",
            "filterBy": [{"fieldName": "direction", "comparator": "EQUALS", "fieldValue": direction}],
        },
        "zoneID": result["zoneID"],
        "resultsLimit": PAGE,
    }
    records: list[dict] = []
    for _ in range(MAX_PAGES):
        page = _ask(url, payload)
        found = page.get("records") or []
        records += found
        marker = page.get("continuationMarker")
        if not marker or not found:
            break
        payload["continuationMarker"] = marker
    title = _value((result.get("share") or {}).get("fields") or {}, "cloudkit.title")
    return Album(str(title or "Shared album"), _new_photos(records))


def _new_photos(records: list[dict]) -> list[Photo]:
    masters = {r["recordName"]: r.get("fields") or {} for r in records if r.get("recordType") == "CPLMaster"}
    photos = []
    for record in records:
        fields = record.get("fields") or {}
        if record.get("recordType") != "CPLAsset" or (_value(fields, "duration") or 0) > 0:
            continue
        master = masters.get((_value(fields, "masterRef") or {}).get("recordName"), {})
        # An edited photo has its own copies; those are what the owner wants to show.
        copy = _best_copy(fields) or _best_copy(master)
        if not copy:
            continue
        added = _value(fields, "addedDate") or _value(fields, "assetDate") or 0
        url = copy["downloadURL"].replace("${f}", "photo." + copy["extension"])
        photos.append(Photo(f"{record['recordName']}:{copy.get('fileChecksum', '')}", int(added), url))
    return photos


def _best_copy(fields: dict) -> dict | None:
    """The smallest copy that is large enough, else the largest. The original is often HEIC: not for us."""
    copies = []
    for name in _COPIES:
        copy, kind = _value(fields, f"res{name}Res"), _value(fields, f"res{name}FileType")
        if not isinstance(copy, dict) or not copy.get("downloadURL") or kind not in _PICTURES:
            continue
        if (copy.get("size") or 0) > MAX_PHOTO:
            continue
        side = max(_value(fields, f"res{name}Width") or 0, _value(fields, f"res{name}Height") or 0)
        copies.append((side, {**copy, "extension": _PICTURES[kind]}))
    return _enough(copies)


def _enough(copies: list[tuple[int, dict]]) -> dict | None:
    if not copies:
        return None
    large = [item for item in copies if item[0] >= ENOUGH]
    chosen = min(large, key=lambda item: item[0]) if large else max(copies, key=lambda item: item[0])
    return chosen[1]


# ---------- older albums ----------
def _read_old(key: str) -> Album:
    host = "p23-sharedstreams.icloud.com"
    for _ in range(3):
        try:
            answer = _ask(f"https://{host}/{key}/sharedstreams/webstream", {"streamCtag": None})
            break
        except AlbumError as err:
            # 330: the album is on another of Apple's servers, which it names.
            moved = err.__cause__
            if not isinstance(moved, HTTPError) or moved.code != 330:
                raise
            host = str(moved.headers.get("X-Apple-MMe-Host") or "")
            if not _STREAMS.fullmatch(host):
                raise AlbumError(UNEXPECTED) from err
    else:
        raise AlbumError(UNEXPECTED)
    photos = []
    for item in answer.get("photos") or []:
        if item.get("mediaAssetType") == "video":
            continue
        copies = [
            (max(int(copy.get("width") or 0), int(copy.get("height") or 0)), copy)
            for copy in (item.get("derivatives") or {}).values()
            if copy.get("checksum") and int(copy.get("fileSize") or 0) <= MAX_PHOTO
        ]
        copy = _enough(copies)
        if copy:
            photos.append(
                (str(item.get("dateCreated") or ""), Photo(item["photoGuid"], 0, "", copy["checksum"]))
            )
    # The order of adding is the order Apple gives them in; show them by the date they were taken.
    for number, (_, photo) in enumerate(photos):
        photo.added = number
    return Album(
        str(answer.get("streamName") or "Shared album"),
        [photo for _, photo in sorted(photos, key=lambda item: item[0])],
        host,
    )
