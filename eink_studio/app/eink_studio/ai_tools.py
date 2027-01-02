"""The tools AI can use, for MCP clients and for Assist in Home Assistant.

A tool does what a person can do in the app, through the same API, so the same checks apply. On top of that
each tool names the permission it needs, and may only touch the screens the user chose (ai.py). There are no
tools for deleting, firmware, Wi-Fi, passwords, connecting sources, button actions or the AI settings.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from . import activity, ai, rain
from .config import Settings
from .devices import CHECKIN_MINUTES
from .gate import ask_app
from .panels import PANELS
from .schedule import DURATIONS, WASTE_DAYS
from .render.templates import TEMPLATE_SPECS, WEATHER_DESIGNS

_LOGGER = logging.getLogger(__name__)
MCP, ASSIST = "mcp", "assist"
WHERE = "E-Ink Studio → Settings → AI control"
OFF = f"AI control is off. The user can turn it on in {WHERE}."


class ToolError(Exception):
    """Something the AI, or the user it talks to, can act on."""


@dataclass
class Answer:
    data: dict
    image: bytes | None = None
    did: str | None = None  # what changed, for the list in Settings


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    properties: dict
    required: tuple[str, ...]
    needs: str | None
    run: Callable[[Call, dict], Awaitable[Answer]]
    changes: bool
    assist: bool

    @property
    def schema(self) -> dict:
        return {
            "type": "object",
            "properties": self.properties,
            "required": list(self.required),
            "additionalProperties": False,
        }

    def public(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {
                "title": self.title,
                "readOnlyHint": not self.changes,
                "destructiveHint": self.changes,
                "openWorldHint": False,
            },
        }


TOOLS: dict[str, Tool] = {}


def tool(name, title, description, properties=None, required=(), *, needs=None, changes=False, assist=False):
    def add(run):
        TOOLS[name] = Tool(
            name, title, description, properties or {}, tuple(required), needs, run, changes, assist
        )
        return run

    return add


class Call:
    """One tool call: the app's own API, and what the user allows right now."""

    def __init__(self, app, settings: Settings, allowed: dict) -> None:
        self.app, self.settings, self.allowed = app, settings, allowed
        self._reach: ai.Reach | None = None

    async def api(self, method: str, path: str, body: dict | None = None, form: dict | None = None):
        path, _, query = path.partition("?")
        headers, data = {}, b""
        if body is not None:
            headers, data = {"content-type": "application/json"}, json.dumps(body).encode()
        elif form is not None:
            headers = {"content-type": "application/x-www-form-urlencoded"}
            data = urlencode(form).encode()
        headers["content-length"] = str(len(data))
        status, back, answer = await ask_app(self.app, method, "/api/" + path, query, headers, data)
        kind = back.get("content-type", "")
        parsed = json.loads(answer) if kind.startswith("application/json") and answer else answer
        if status >= 400:
            detail = parsed.get("detail") if isinstance(parsed, dict) else None
            raise ToolError(detail if isinstance(detail, str) else f"The app could not do this ({status}).")
        return parsed

    @property
    def reach(self) -> ai.Reach:
        if self._reach is None:
            self._reach = ai.Reach(self.settings)
        return self._reach

    def may(self, permission: str) -> bool:
        return self.allowed["permissions"][permission]

    def need(self, permission: str) -> None:
        if not self.may(permission):
            raise ToolError(f'The user has not allowed "{ai.PERMISSIONS[permission]}". It is in {WHERE}.')

    def stay_within(self, touched: set[str], what: str) -> None:
        if touched - set(self.allowed["screens"]):
            raise ToolError(
                f"{what} is used by a screen that AI may not control, so it was not changed. "
                f"The user can allow more screens in {WHERE}, or you can make a new one."
            )

    async def screens(self) -> list[dict]:
        return [d for d in await self.api("GET", "devices") if d["id"] in self.allowed["screens"]]

    async def pick_screens(self, wanted: list[str]) -> list[dict]:
        screens = await self.screens()
        if not screens:
            raise ToolError(f"The user has not chosen any screen for AI yet. That is in {WHERE}.")
        if not wanted:
            raise ToolError("Choose one or more screens.")
        picked = {screen["id"]: screen for screen in (_pick(screens, value, "screen") for value in wanted)}
        return list(picked.values())

    async def items(self) -> list[dict]:
        return await self.api("GET", "designs")

    async def pick_item(self, wanted: str) -> dict:
        return _pick(await self.items(), wanted, "item")

    async def pick_playlist(self, wanted: str) -> dict:
        return _pick(await self.api("GET", "playlists"), wanted, "playlist")

    async def item_image(self, item_id: str, orientation: str = "landscape") -> bytes:
        return await self.api("GET", f"designs/{item_id}/preview?shape={orientation}")


def _pick(rows: list[dict], wanted: str, what: str) -> dict:
    """By ID, or by name when that is clear."""
    wanted = wanted.strip()
    for row in rows:
        if row["id"] == wanted:
            return row
    named = [row for row in rows if str(row.get("name", "")).strip().casefold() == wanted.casefold()]
    if len(named) == 1:
        return named[0]
    if named:
        ids = ", ".join(row["id"] for row in named)
        raise ToolError(f'There is more than one {what} called "{wanted}". Use an ID: {ids}')
    names = ", ".join(f'"{row.get("name")}"' for row in rows[:20])
    raise ToolError(f'There is no {what} "{wanted}" that AI can use.' + (f" Known: {names}" if names else ""))


# ---------- what each kind of item takes ----------
_COLOURS = ["black", "white", "yellow", "red"]
_OPTIONS = {
    "weight": ["regular", "bold"],
    "scale": ["S", "M", "L"],
    "header_case": ["upper", "as typed"],
    "size": ["S", "M", "L", "XL"],
    "alignment": ["left", "center", "right"],
    "show": ["today", "3 days", "week"],
    "period": [rain.PERIOD, "3 hours", "day", "week"],
    "layout": ["side", "stacked"],
    "split": ["even", "first", "second"],
    "highlight_today": ["true", "false"],
    "count": ["nights", "days"],
    "cheap_hours": ["1", "2", "3", "4", "6"],
    "alert": ["auto", "false", "true"],
    "show_max": ["3", "4", "5", "6", "7", "8"],
    "design": [design["id"] for design in WEATHER_DESIGNS],
    "colour_scheme": [f"{text}-{back}" for text in _COLOURS for back in _COLOURS if text != back],
}
# Per type: what must be in `values` without a source, and which kinds of source it can follow.
_TYPES = {
    "text": (("text",), ()),
    "notification": (("title",), ()),
    "agenda": (("events",), ("calendar", "feed")),
    "reminders": (("items",), ("todo",)),
    "weekly_menu": (("days",), ("todo", "calendar", "note")),
    "sensor": (("friendly_name", "value"), ("sensor",)),
    "weather": ((), ("weather", "rain")),
    "countdown": (("title", "until"), ()),
    "birthdays": (("people",), ()),
    "waste": (("events",), ("calendar", "feed")),
    "prices": ((), ("sensor",)),
    "rooms": ((), ("rooms",)),
    "obsidian": ((), ("note",)),
    "combo": (("first", "second"), ()),
}
_REFRESH = {
    "sensor": "sensor_entity",
    "calendar": "calendar_entity",
    "todo": "todo_entity",
    "weather": "weather_entity",
    "note": "obsidian",
    "feed": "ics",
    "rain": "rain",
    "rooms": "rooms",
}
_WITHOUT_ID = ("feed", "rain", "rooms")
_SOURCE_NAMES = {
    ("agenda", "calendar"): "Home Assistant calendar",
    ("agenda", "feed"): "ICS feed",
    ("waste", "calendar"): "Home Assistant calendar",
    ("waste", "feed"): "ICS feed",
    ("weekly_menu", "calendar"): "Home Assistant calendar",
    ("weekly_menu", "todo"): "Home Assistant todo",
    ("weekly_menu", "note"): "Obsidian",
}
# Filled by the source, or set through `source`.
_LIVE = {"value", "unit", "events", "items", "days"}
_BY_SOURCE = {
    "source",
    "entity_id",
    "calendar_entity_id",
    "todo_entity_id",
    "weather_entity_id",
    "obsidian_note",
}
_SPECS = {spec["id"]: spec for spec in TEMPLATE_SPECS if spec["id"] in _TYPES}


def _fields(type_: str) -> dict[str, dict]:
    return {f["key"]: f for f in _SPECS[type_]["fields"] if f["key"] not in _BY_SOURCE}


def _options(key: str, default: str) -> list[str] | None:
    if key in _OPTIONS:
        return _OPTIONS[key]
    if key.endswith("_colour"):
        off = default == "none" or key == "warning_colour"
        return [*_COLOURS, "auto", *(["none"] if off else [])]
    return None


def _clean_values(type_: str, values: dict) -> dict[str, str]:
    fields, clean = _fields(type_), {}
    for key, value in values.items():
        if key not in fields:
            raise ToolError(
                f'"{type_}" has no value "{key}". It takes: {", ".join(fields) or "only a source"}.'
            )
        if isinstance(value, bool):
            value = "true" if value else "false"
        if not isinstance(value, (str, int, float)):
            raise ToolError(f'"{key}" must be text.')
        options = _options(key, fields[key]["default"])
        if options and str(value) not in options:
            raise ToolError(f'"{key}" can be: {", ".join(options)}.')
        clean[key] = str(value)
    design = next((d for d in WEATHER_DESIGNS if type_ == "weather" and d["id"] == clean.get("design")), None)
    return {**design["values"], **clean} if design else clean


async def _refresh_of(call: Call, type_: str, source: dict, given: dict) -> tuple[dict, dict]:
    """A source as the app saves it, and the values that name it."""
    kind, id_ = source.get("kind"), source.get("id") or ""
    if kind == "none":
        return {"enabled": False}, {"source": "manual"} if type_ in ("agenda", "waste", "weekly_menu") else {}
    if kind not in _TYPES[type_][1]:
        kinds = ", ".join(_TYPES[type_][1]) or "none: write its values yourself"
        raise ToolError(f'"{type_}" can follow these kinds of source: {kinds}.')
    call.need("sources")
    if kind not in _WITHOUT_ID and not id_:
        raise ToolError("Give the id of the source, as find_sources lists it.")
    soon = kind == "rain" or given.get("period") == rain.PERIOD  # a shower does not wait for an hour
    usual = 15 if soon else 30 if kind == "rooms" else 60
    refresh = {"enabled": True, "interval_minutes": source.get("interval_minutes", usual)}
    refresh[_REFRESH[kind]] = True if kind in _WITHOUT_ID else id_
    name = _SOURCE_NAMES.get((type_, kind))
    return refresh, {"source": name} if name else {}


async def _compose(call: Call, type_: str, args: dict, item: dict | None) -> tuple[dict, dict | None]:
    """The values and the source of a new item, or of `item` with these changes."""
    given = _clean_values(type_, args.get("values") or {})
    if type_ == "rooms" and {"rooms", "outdoor"} & set(given):
        call.need("sources")  # these values say which sensors are read
    if type_ == "combo":
        for key in ("first", "second"):
            if key in given:
                given[key] = (await call.pick_item(given[key]))["id"]
    if item:
        values = {key: value for key, value in (item.get("config") or {}).items() if value is not None}
        refresh, named = item.get("source_refresh"), {}
    else:
        values = {key: field["default"] for key, field in _fields(type_).items() if field.get("style")}
        if type_ == "weather":
            values.update({"period": "day", **WEATHER_DESIGNS[0]["values"]})
        for key in (
            "show",
            "layout",
            "split",
            "show_max",
            "highlight_today",
            "alert",
            "count",
            "cheap_hours",
        ):
            if key in _fields(type_):
                values[key] = _fields(type_)[key]["default"]
        refresh, named = None, {}
    if args.get("source"):
        refresh, named = await _refresh_of(call, type_, args["source"], given)
    follows = bool(refresh and refresh.get("enabled"))
    values.update({**named, **given})
    if not item and not follows:
        missing = [key for key in _TYPES[type_][0] if not given.get(key)]
        if missing or type_ in ("weather", "obsidian", "prices", "rooms"):
            raise ToolError(
                f'A new "{type_}" needs '
                + (f"values for {', '.join(missing)}" if missing else "a source")
                + (" or a source." if missing and _TYPES[type_][1] else ".")
            )
        if type_ in ("agenda", "waste", "weekly_menu"):
            values["source"] = "manual"
    if follows:
        if fixed := sorted(_LIVE & set(given)):
            raise ToolError(f"{', '.join(fixed)} comes from the source of this item. Leave it out.")
        body = {"template_id": type_, "values": values, "refresh": refresh}
        body["picked"] = item is None or bool(args.get("source"))
        filled = await call.api("POST", "home-assistant/fill", body)
        values = {**filled, **named, **given}
        if refresh.get("obsidian"):
            values["obsidian_note"] = refresh["obsidian"]
    return values, refresh


def _item_line(item: dict) -> dict:
    refresh = item.get("source_refresh") or {}
    line = {"id": item["id"], "name": item["name"], "type": item.get("template") or item.get("type")}
    if refresh.get("enabled"):
        line["follows_a_source"] = True
    if item.get("stale_since"):
        line["not_updated_since"] = item["stale_since"]
    return line


def _screen_line(screen: dict, names: dict[str, str]) -> dict:
    assignment = screen.get("assignment") or {}
    line = {
        "id": screen["id"],
        "name": screen["name"],
        "orientation": screen["settings"].get("orientation", "landscape"),
        "shows": (screen.get("current_item") or {}).get("name"),
        "playlist": names.get(assignment.get("playlist_id")),
        "temporary": bool(screen.get("override")),
        "paused": bool(screen.get("paused")),
        "battery_percent": screen.get("battery_percent"),
        "simulated": screen.get("kind") == "simulator"
        and not screen.get("ble_address")
        and not screen.get("wifi"),
    }
    if screen.get("available") is False:
        line["not_seen_when_expected"] = True
    if screen.get("waiting_for_checkin"):
        line["changes_at_next_checkin"] = screen.get("next_checkin")
    if screen.get("needs_send"):
        line["must_be_sent_by_hand_from_the_app"] = True
    return line


# ---------- the tools ----------
_SCREENS = {
    "type": "array",
    "items": {"type": "string"},
    "description": "Names or IDs of screens, from get_overview",
}
_ORIENTATION = {"type": "string", "enum": ["landscape", "portrait"], "description": "How the screen hangs"}
_TIME = {"type": "string", "description": "HH:MM, or empty for none"}


@tool(
    "get_overview",
    "Overview",
    "Start here. The screens AI may control and what they show now, the items in the library, the playlists, "
    "the rules, and what the user allows AI to do.",
    assist=True,
)
async def get_overview(call: Call, args: dict) -> Answer:
    items, screens = await call.items(), await call.screens()
    playlists, rules = await call.api("GET", "playlists"), await call.api("GET", "rules")
    named = {screen["id"]: screen["name"] for screen in screens}
    item_names = {item["id"]: item["name"] for item in items}

    def where(ids) -> dict:
        others = len([id_ for id_ in ids if id_ not in named])
        line = {"screens": [named[id_] for id_ in ids if id_ in named]}
        # Says that there are more, not which.
        return {**line, "also_on_screens_ai_may_not_control": True} if others else line

    data = {
        "screens": [_screen_line(s, {p["id"]: p["name"] for p in playlists}) for s in screens],
        "items": [_item_line(item) for item in items],
        "playlists": [
            {
                "id": p["id"],
                "name": p["name"],
                "items": [item_names.get(id_, id_) for id_ in p["design_ids"]],
                "interval_seconds": p["interval_seconds"],
                "enabled": p["enabled"],
                **where(sorted(call.reach.of_playlist(p["id"]))),
            }
            for p in playlists
        ],
        "rules": [
            {
                "id": r["id"],
                "name": r["name"],
                "enabled": r["enabled"],
                "trigger": r["trigger"],
                "shows": item_names.get(r["design_id"]),
                "duration": r["duration"],
                **where(sorted(call.reach.of_rule(r))),
            }
            for r in rules
        ],
        "allowed": [text for key, text in ai.PERMISSIONS.items() if call.may(key)],
        "not_allowed": [text for key, text in ai.PERMISSIONS.items() if not call.may(key)],
    }
    if not screens:
        data["note"] = f"The user has not chosen any screen for AI yet. That is in {WHERE}."
    return Answer(data)


@tool(
    "get_item",
    "Look at an item",
    "The values of one item, and a picture of it as the panel shows it.",
    {"item": {"type": "string", "description": "Name or ID"}, "orientation": _ORIENTATION},
    ["item"],
)
async def get_item(call: Call, args: dict) -> Answer:
    item = await call.pick_item(args["item"])
    data = {**_item_line(item), "values": item.get("config") or {}, "source": item.get("source_refresh")}
    data["can_be_changed_by_ai"] = item.get("template") in _TYPES
    return Answer(data, await call.item_image(item["id"], args.get("orientation", "landscape")))


@tool(
    "get_screen",
    "Look at a screen",
    "The settings of one screen, and a picture of what it shows now.",
    {"screen": {"type": "string", "description": "Name or ID"}},
    ["screen"],
)
async def get_screen(call: Call, args: dict) -> Answer:
    screen = (await call.pick_screens([args["screen"]]))[0]
    playlists = {p["id"]: p["name"] for p in await call.api("GET", "playlists")}
    kept = ("checkin_minutes", "orientation", "quiet", "night")
    data = {
        **_screen_line(screen, playlists),
        "settings": {key: screen["settings"].get(key) for key in kept},
        "colours": list(PANELS[screen["panel"]]["colours"]),
    }
    try:
        image = await call.api("GET", f"devices/{quote(screen['id'])}/preview")
    except ToolError:
        image = None
    return Answer({key: value for key, value in data.items() if value is not None}, image)


@tool(
    "describe_item_types",
    "Kinds of items",
    "Which kinds of items you can make, with their values, the options of each value and the sources they can "
    "follow. Read this before preview_item or save_item.",
    needs="items",
)
async def describe_item_types(call: Call, args: dict) -> Answer:
    kinds = []
    for type_, (required, sources) in _TYPES.items():
        values = {}
        for key, field in _fields(type_).items():
            entry = {"label": field["label"]}
            if options := _options(key, field["default"]):
                entry["options"] = options
            if field.get("style"):
                entry["default"] = field["default"]
            if field.get("multiline"):
                entry["one_per_line"] = True
            values[key] = entry
        kinds.append(
            {
                "type": type_,
                "about": _SPECS[type_]["description"],
                "values": values,
                "needed_without_a_source": list(required),
                "sources": list(sources),
            }
        )
    fonts = await call.api("GET", "fonts")
    return Answer(
        {
            "types": kinds,
            "typefaces": ["sans", "serif", "mono", *(f["name"] for f in fonts["families"])],
            "good_to_know": [
                "A screen is 400×300 in four inks: black, white, yellow and red. Large and few words read best.",
                "agenda events are lines like '09:00  Coffee'; weekly_menu days are seven lines, Monday first.",
                "countdown until is a date like 2026-07-18. birthdays people and waste events are lines with a "
                "date, day first: 'Emma 12-03-2018' or '5-1 Paper'. Without a year it comes back every year. Waste "
                "can also be 'every Tuesday Organic' or 'every 2 weeks from 5-1-2027 Paper'.",
                "combo puts two items on one screen; first and second are names or IDs of items.",
                "rooms, with a source of kind rooms, proposes the rooms of the house when you leave its values "
                "out. To choose: lines like 'sensor.attic|Attic|Top floor|14|24' (id, name, floor, comfortable "
                "from and to), the top of the house first. outdoor is the id of a sensor or weather service.",
            ],
        }
    )


_SOURCE = {
    "type": "object",
    "description": "Lets the item update by itself. kind and id come from find_sources; kind none stops it.",
    "properties": {
        "kind": {"type": "string", "enum": [*_REFRESH, "none"]},
        "id": {"type": "string"},
        "interval_minutes": {"type": "integer", "minimum": 15, "maximum": 1440},
    },
    "required": ["kind"],
    "additionalProperties": False,
}
_VALUES = {"type": "object", "description": "Values of this type, from describe_item_types"}


@tool(
    "preview_item",
    "Try an item",
    "Draws a new item, or a change to one, without saving anything. Look at the picture: is all text readable "
    "and nothing cut off? Improve it before you use save_item.",
    {
        "item": {"type": "string", "description": "Name or ID, to try a change to an item"},
        "type": {"type": "string", "enum": list(_TYPES), "description": "For a new item"},
        "values": _VALUES,
        "source": _SOURCE,
        "orientation": _ORIENTATION,
    },
    needs="items",
)
async def preview_item(call: Call, args: dict) -> Answer:
    item, type_ = await _which(call, args)
    values, _ = await _compose(call, type_, args, item)
    form = {"values": json.dumps(values), "shape": args.get("orientation", "landscape")}
    if item and item.get("colour_style"):
        form["style"] = item["colour_style"]
    return Answer({"saved": False}, await call.api("POST", f"templates/{type_}/preview", form=form))


async def _which(call: Call, args: dict) -> tuple[dict | None, str]:
    if not args.get("item"):
        if not args.get("type"):
            raise ToolError("Give the type of the new item, or the item to change.")
        return None, args["type"]
    item = await call.pick_item(args["item"])
    type_ = item.get("template")
    if type_ not in _TYPES:
        raise ToolError("AI cannot change photos, drawings and albums. The user can, in the app.")
    if args.get("type") not in (None, type_):
        raise ToolError(f'This item is a "{type_}", and that cannot change. Make a new item instead.')
    return item, type_


@tool(
    "save_item",
    "Save an item",
    "Adds an item to the library, or changes one. Only the values you give change. A new item is not on a screen "
    "yet: use show_on_screen. A changed item changes on every screen that shows it.",
    {
        "item": {
            "type": "string",
            "description": "Name or ID of the item to change; leave out for a new one",
        },
        "type": {"type": "string", "enum": list(_TYPES), "description": "For a new item"},
        "name": {"type": "string", "description": "Up to 80 characters; needed for a new item"},
        "values": _VALUES,
        "source": _SOURCE,
    },
    needs="items",
    changes=True,
)
async def save_item(call: Call, args: dict) -> Answer:
    item, type_ = await _which(call, args)
    if item:
        call.stay_within(call.reach.of_item(item["id"]), "This item")
        payload = {"name": args.get("name", item["name"])}
        if args.get("values") or args.get("source"):
            payload["config"], refresh = await _compose(call, type_, args, item)
            if args.get("source"):
                payload["source_refresh"] = refresh
        saved = await call.api("PUT", f"designs/{item['id']}", payload)
        did = f"Changed the item {saved['name']}"
    else:
        if not args.get("name"):
            raise ToolError("Give the new item a name.")
        values, refresh = await _compose(call, type_, args, None)
        form = {"name": args["name"], "template_id": type_, "values": json.dumps(values)}
        form["source_refresh"] = json.dumps(refresh or {})
        saved = await call.api("POST", "designs/template", form=form)
        did = f"Added the item {saved['name']}"
    return Answer({"saved": True, **_item_line(saved)}, await call.item_image(saved["id"]), did)


@tool(
    "find_sources",
    "Find data to show",
    "Sensors, calendars, to-do lists and weather from Home Assistant, the calendar feed, and screen notes from "
    "Obsidian. Use the id as source in save_item, or as entity in save_rule. The kinds feed, rain and "
    "rooms need no id as source; rain is the rain of the next two hours at home, for a weather item with period "
    "2 hours, and rooms lists what can tell the temperature of a room, for an item of type rooms.",
    {
        "kind": {
            "type": "string",
            "enum": ["sensor", "calendar", "todo", "weather", "light", "note", "feed", "rain", "rooms"],
        },
        "query": {"type": "string", "description": "Only names, areas and ids with this text"},
    },
    ["kind"],
    needs="sources",
)
async def find_sources(call: Call, args: dict) -> Answer:
    kind, query = args["kind"], args.get("query", "").casefold()
    if kind == "feed":
        return Answer({"connected": bool((await call.api("GET", "sources/ics/status")).get("connected"))})
    if kind == "rain":
        return Answer({"connected": bool((await call.api("GET", "sources/rain/status")).get("connected"))})
    if kind == "note":
        found = [
            {"id": n["path"], "name": n["title"], "layout": n["layout"]}
            for n in await call.api("GET", "sources/obsidian/screens")
        ]
    elif not call.settings.is_ha_app:
        raise ToolError("The app runs without Home Assistant, so there are no such sources.")
    elif kind == "rooms":
        keys = ("name", "area", "floor", "value", "unit", "outside")
        choices = (await call.api("GET", "home-assistant/rooms"))["rooms"]
        found = [{"id": c["entity_id"], **{key: c[key] for key in keys}} for c in choices]
    elif kind == "sensor":
        found = [
            {"id": s["entity_id"], **{key: s.get(key) for key in ("name", "area", "state", "value", "unit")}}
            for s in await call.api("GET", "home-assistant/sensors")
        ]
    else:
        found = [
            {"id": e["entity_id"], "name": e["name"], "state": e["state"]}
            for e in await call.api("GET", f"home-assistant/entities?domain={kind}")
        ]
    hits = [s for s in found if query in " ".join(str(v) for v in s.values()).casefold()]
    return Answer({"sources": hits[:50], "more": max(0, len(hits) - 50)})


@tool(
    "show_on_screen",
    "Show on a screen",
    "Puts an item or a playlist on one or more screens. With how_long hour an item is temporary and the screen "
    "then goes back to what it had; otherwise it replaces what the screen has. Battery frames change at their "
    "next check-in.",
    {
        "screens": _SCREENS,
        "item": {"type": "string", "description": "Name or ID of an item"},
        "playlist": {"type": "string", "description": "Name or ID of a playlist, instead of an item"},
        "how_long": {
            "type": "string",
            "enum": ["until_changed", "hour"],
            "description": "until_changed is what happens when you leave this out",
        },
    },
    ["screens"],
    needs="show",
    changes=True,
    assist=True,
)
async def show_on_screen(call: Call, args: dict) -> Answer:
    screens = await call.pick_screens(args["screens"])
    if bool(args.get("item")) == bool(args.get("playlist")):
        raise ToolError("Give an item or a playlist.")
    names = {p["id"]: p["name"] for p in await call.api("GET", "playlists")}
    before = [_screen_line(screen, names) for screen in screens]
    ids, brief = [screen["id"] for screen in screens], args.get("how_long") == "hour"
    if args.get("playlist"):
        if brief:
            raise ToolError("Only an item can be shown for an hour.")
        thing = await call.pick_playlist(args["playlist"])
        assignment = {"type": "playlist", "playlist_id": thing["id"]}
    else:
        thing = await call.pick_item(args["item"])
        assignment = {"type": "item", "item_id": thing["id"], "slice": None}
    if brief:
        for id_ in ids:
            body = {"action": "temporary", "item_id": thing["id"], "duration": "hour"}
            await call.api("POST", f"devices/{quote(id_)}/playback", body)
    else:
        await call.api("POST", "devices/assign", {"device_ids": ids, "assignment": assignment})
    now = [_screen_line(s, names) for s in await call.screens() if s["id"] in ids]
    on = ", ".join(screen["name"] for screen in screens)
    did = f"Showed {thing['name']} on {on}" + (" for an hour" if brief else "")
    return Answer({"screens": now, "before": before}, did=did)


@tool(
    "control_screen",
    "Pause, resume or go on",
    "Pauses or resumes the playlist of a screen, goes to its next item, or ends something temporary (return).",
    {
        "screen": {"type": "string", "description": "Name or ID"},
        "action": {"type": "string", "enum": ["pause", "resume", "next", "return"]},
    },
    ["screen", "action"],
    needs="show",
    changes=True,
    assist=True,
)
async def control_screen(call: Call, args: dict) -> Answer:
    screen, action = (await call.pick_screens([args["screen"]]))[0], args["action"]
    if action != "return":  # a group goes through a playlist together
        call.stay_within(set((screen.get("playback") or {}).get("screens", [])), "This playlist")
    body = {"action": action}
    if action == "next":
        playlist_id = (screen.get("assignment") or {}).get("playlist_id")
        if not playlist_id or not screen.get("playback"):
            raise ToolError("This screen has no playlist to go on with.")
        count = len((await call.pick_playlist(playlist_id))["design_ids"])
        body = {"action": "jump", "index": (screen["playback"]["index"] + 1) % count}
    await call.api("POST", f"devices/{quote(screen['id'])}/playback", body)
    names = {p["id"]: p["name"] for p in await call.api("GET", "playlists")}
    now = next(s for s in await call.screens() if s["id"] == screen["id"])
    did = {
        "pause": "Paused the playlist on",
        "resume": "Resumed the playlist on",
        "next": "Went to the next item on",
        "return": "Ended what was temporary on",
    }[action]
    return Answer({"screen": _screen_line(now, names)}, did=f"{did} {screen['name']}")


@tool(
    "send_message",
    "Put a message on a screen",
    "Shows a short message on one or more screens for an hour; then they go back to what they had.",
    {
        "screens": _SCREENS,
        "title": {"type": "string", "description": "Up to 80 characters"},
        "message": {"type": "string", "description": "Up to 500 characters; short reads best"},
    },
    ["screens", "message"],
    needs="notify",
    changes=True,
    assist=True,
)
async def send_message(call: Call, args: dict) -> Answer:
    screens = await call.pick_screens(args["screens"])
    title, message = args.get("title", "").strip() or "Message", args["message"].strip()
    if not message or len(message) > 500 or len(title) > 80:
        raise ToolError("Give a message of up to 500 characters and a title of up to 80.")
    values = {"title": title, "subtitle": message}
    # An earlier message that no screen, playlist or rule uses is written over, so the library does not fill up.
    free = next(
        (
            item
            for item in await call.items()
            if item["name"] == _MESSAGE_NAME
            and item.get("template") == "notification"
            and not call.reach.of_item(item["id"])
            and not any(item["id"] in p["design_ids"] for p in call.reach.playlists)
            and not any(item["id"] == r["design_id"] for r in call.reach.rules)
        ),
        None,
    )
    if free:
        item = await call.api("PUT", f"designs/{free['id']}", {"config": {**free["config"], **values}})
    else:
        form = {"name": _MESSAGE_NAME, "template_id": "notification", "values": json.dumps(values)}
        item = await call.api("POST", "designs/template", form=form)
    for screen in screens:
        body = {"action": "temporary", "item_id": item["id"], "duration": "hour"}
        await call.api("POST", f"devices/{quote(screen['id'])}/playback", body)
    on = ", ".join(screen["name"] for screen in screens)
    return Answer(
        {"shown_on": [s["name"] for s in screens], "for": "an hour"},
        await call.item_image(item["id"]),
        f"Put a message on {on}",
    )


_MESSAGE_NAME = "Message from AI"


@tool(
    "save_playlist",
    "Save a playlist",
    "Makes a playlist, or changes one; what you leave out stays as it is. A new playlist is on no screen yet: use "
    "show_on_screen.",
    {
        "playlist": {
            "type": "string",
            "description": "Name or ID of the one to change; leave out for a new one",
        },
        "name": {"type": "string"},
        "items": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Names or IDs of items, in order. Replaces the whole list",
        },
        "interval_seconds": {
            "type": "integer",
            "minimum": 60,
            "maximum": 604800,
            "description": "How long each item stays. Every change costs a battery frame energy; 3600 is usual",
        },
        "order": {"type": "string", "enum": ["listed", "shuffled"]},
        "quiet_from": _TIME,
        "quiet_to": _TIME,
        "times": {
            "type": "array",
            "description": "Items that only show at some days or hours, or stay for their own time",
            "items": {
                "type": "object",
                "properties": {
                    "item": {"type": "string"},
                    "days": {
                        "type": "array",
                        "items": {"type": "integer", "minimum": 0, "maximum": 6},
                        "description": "0 is Monday",
                    },
                    "from": _TIME,
                    "to": _TIME,
                    "seconds": {"type": "integer", "minimum": 60, "maximum": 604800},
                    "skip_empty": {"type": "boolean"},
                },
                "required": ["item"],
                "additionalProperties": False,
            },
        },
    },
    needs="playlists",
    changes=True,
)
async def save_playlist(call: Call, args: dict) -> Answer:
    old = await call.pick_playlist(args["playlist"]) if args.get("playlist") else None
    if old:
        call.stay_within(call.reach.of_playlist(old["id"]), "This playlist")
    elif not args.get("name") or not args.get("items"):
        raise ToolError("A new playlist needs a name and items.")
    items = await call.items()
    payload = {
        "name": args.get("name", (old or {}).get("name")),
        "design_ids": [_pick(items, value, "item")["id"] for value in args["items"]]
        if "items" in args
        else old["design_ids"],
        "interval_seconds": args.get("interval_seconds", (old or {}).get("interval_seconds", 3600)),
    }
    if "order" in args:
        payload["order"] = args["order"]
    for key, field in (("quiet_from", "quiet_start"), ("quiet_to", "quiet_end")):
        if key in args:
            payload[field] = args[key]
    if "times" in args:
        own = dict((old or {}).get("item_settings") or {})
        for entry in args["times"]:
            item_id = _pick(items, entry["item"], "item")["id"]
            own[item_id] = {key: entry[key] for key in ("seconds", "skip_empty") if key in entry}
            if {"days", "from", "to"} & set(entry):
                own[item_id]["when"] = {key: entry.get(key) for key in ("days", "from", "to")}
        payload["item_settings"] = own
    if old:
        saved = await call.api("PUT", f"playlists/{old['id']}", payload)
    else:
        saved = await call.api("POST", "playlists", payload)
    names = {item["id"]: item["name"] for item in items}
    data = {"id": saved["id"], "name": saved["name"], "items": [names[id_] for id_ in saved["design_ids"]]}
    data["interval_seconds"] = saved["interval_seconds"]
    return Answer(data, did=f"{'Changed' if old else 'Added'} the playlist {saved['name']}")


# What a rule with entities waits for: one of these.
_WAITS_FOR = ("to_state", "above", "below")


@tool(
    "save_rule",
    "Prepare a rule",
    "Makes a rule, or changes one: at a time of day, or when something in Home Assistant gets a state, show an "
    "item on some screens. In the title and subtitle of a notification, {name} and {value} become the name and the "
    "value of the entity it is about. A rule you save is always off. Tell the user to check it and switch it on under Rules.",
    {
        "rule": {"type": "string", "description": "Name or ID of the one to change; leave out for a new one"},
        "name": {"type": "string"},
        "item": {"type": "string", "description": "Name or ID of the item to show"},
        "screens": _SCREENS,
        "at": {"type": "string", "description": "HH:MM, for a rule at a time of day"},
        "days": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Days for a rule at a time: 0 is Monday, 6 is Sunday. Leave out for every day",
        },
        "until": {
            "type": "string",
            "description": "HH:MM, for a rule at a time: shows the item until this time, also past midnight, in "
            "place of duration",
        },
        "waste": {
            "type": "string",
            "enum": [*WASTE_DAYS],
            "description": "For a waste item, in place of days: only when a bin goes out. day_before with at 17:00 "
            "and until 09:00 suits most homes",
        },
        "entities": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Entity IDs, instead of a time. find_sources lists them",
        },
        "to_state": {"type": "string", "description": "The state that starts the rule, such as on"},
        "above": {
            "type": "number",
            "description": "Instead of to_state: starts when a sensor goes above this",
        },
        "below": {
            "type": "number",
            "description": "Instead of to_state: starts when a sensor goes below this",
        },
        "for_minutes": {
            "type": "integer",
            "description": "For entities: only once it has been so for this many minutes. A washing machine is "
            "done when its power is below 5 W for 3 minutes. 0 is right away",
        },
        "match": {"type": "string", "enum": ["any", "all"]},
        "duration": {
            "type": "string",
            "enum": [*map(str, DURATIONS), "until_change", "until_press"],
            "description": "Seconds, or until_change for a rule with entities. until_press: until someone presses "
            "the button of a screen that shows it, and then it leaves all of them",
        },
    },
    needs="rules",
    changes=True,
)
async def save_rule(call: Call, args: dict) -> Answer:
    old = _pick(await call.api("GET", "rules"), args["rule"], "rule") if args.get("rule") else None
    if old:
        call.stay_within(call.reach.of_rule(old), "This rule")
    elif not all(args.get(key) for key in ("name", "item", "screens")):
        raise ToolError("A new rule needs a name, an item and screens.")
    if args.get("at") and args.get("entities"):
        raise ToolError("A rule starts at a time or by entities, not both.")
    if args.get("at"):
        trigger = {"type": "time", "at": args["at"], "days": args.get("days")}
        was = old["trigger"] if old else {}
        for key, instead in (
            ("until", "duration"),
            ("waste", "days"),
        ):  # what it had stays, or one replaces it
            if key in args or (key in was and instead not in args):
                trigger[key] = args.get(key, was.get(key))
    elif args.get("entities"):
        trigger = {"type": "state", "entity_ids": args["entities"], "match": args.get("match", "any")}
        trigger.update({key: args[key] for key in (*_WAITS_FOR, "for_minutes") if key in args})
    elif old:
        trigger = dict(old["trigger"])
        if trigger["type"] == "state":
            if any(key in args for key in _WAITS_FOR):  # one of them, in place of what it was
                trigger = {key: value for key, value in trigger.items() if key not in _WAITS_FOR}
            trigger.update({key: args[key] for key in (*_WAITS_FOR, "match", "for_minutes") if key in args})
        else:
            if "days" in args:
                trigger.pop("waste", None)
            if "duration" in args:
                trigger.pop("until", None)
            trigger.update({key: args[key] for key in ("days", "until", "waste") if key in args})
    else:
        raise ToolError("Say when: a time (at), or entities with to_state, above or below.")
    payload = {"name": args.get("name", (old or {}).get("name")), "trigger": trigger, "enabled": False}
    payload["design_id"] = (
        (await call.pick_item(args["item"]))["id"] if args.get("item") else old["design_id"]
    )
    if "screens" in args:
        payload["target_device_ids"] = [s["id"] for s in await call.pick_screens(args["screens"])]
    if "duration" in args:
        wanted = args["duration"]
        payload["duration"] = int(wanted) if wanted.isdigit() else wanted
    if old:
        saved = await call.api("PUT", f"rules/{old['id']}", payload)
    else:
        saved = await call.api("POST", "rules", payload)
    data = {key: saved[key] for key in ("id", "name", "trigger", "duration", "enabled")}
    data["next_step"] = "The rule is off. The user checks it and switches it on in the app, under Rules."
    return Answer(data, did=f"{'Changed' if old else 'Prepared'} the rule {saved['name']} (off)")


@tool(
    "update_screen",
    "Change a screen",
    "Changes the name of a screen, how often it checks in, how it hangs, its quiet hours or its night mode. Only "
    "what you give changes.",
    {
        "screen": {"type": "string", "description": "Name or ID"},
        "name": {"type": "string", "description": "A new name, up to 60 characters"},
        "checkin_minutes": {
            "type": "integer",
            "enum": sorted(CHECKIN_MINUTES),
            "description": "More often costs more battery",
        },
        "orientation": _ORIENTATION,
        "quiet_from": _TIME,
        "quiet_to": _TIME,
        "night_from": _TIME,
        "night_to": _TIME,
    },
    ["screen"],
    needs="screens",
    changes=True,
)
async def update_screen(call: Call, args: dict) -> Answer:
    screen = (await call.pick_screens([args["screen"]]))[0]
    if len(args) == 1:
        raise ToolError("Say what to change.")
    changed = dict(screen["settings"])
    for key in ("checkin_minutes", "orientation"):
        if key in args:
            changed[key] = args[key]
    for key in ("quiet", "night"):
        given = {end: args[f"{key}_{end}"] or None for end in ("from", "to") if f"{key}_{end}" in args}
        if given:
            window = {**(changed[key] or {"from": None, "to": None}), **given}
            changed[key] = None if key == "night" and not any(window.values()) else window
    path = f"devices/{quote(screen['id'])}"
    if changed != screen["settings"]:
        await call.api("PUT", path + "/settings", changed)
    if "name" in args:
        await call.api("PATCH", path, {"name": args["name"]})
    now = next(s for s in await call.screens() if s["id"] == screen["id"])
    kept = ("checkin_minutes", "orientation", "quiet", "night")
    data = {"name": now["name"], "settings": {key: now["settings"][key] for key in kept}}
    return Answer(data, did=f"Changed the settings of {now['name']}")


# ---------- calling them ----------
_KINDS = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _check(schema: dict, value, name: str) -> None:
    """The part of JSON Schema that the tools use."""
    kind = _KINDS[schema["type"]]
    if not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
        raise ToolError(f"{name} must be of type {schema['type']}.")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{name} can be: {', '.join(str(option) for option in schema['enum'])}.")
    if kind is int and not schema.get("minimum", value) <= value <= schema.get("maximum", value):
        raise ToolError(f"{name} must be from {schema['minimum']} to {schema['maximum']}.")
    if kind is list and "items" in schema:
        if len(value) > 100:
            raise ToolError(f"{name} has too many entries.")
        for entry in value:
            _check(schema["items"], entry, name)
    if kind is dict and "properties" in schema:
        if missing := [key for key in schema.get("required", []) if key not in value]:
            raise ToolError(f"{name} needs {', '.join(missing)}.")
        for key, entry in value.items():
            if key not in schema["properties"]:
                raise ToolError(f"{name} does not know {key}.")
            _check(schema["properties"][key], entry, key)


def open_to(settings: Settings, channel: str) -> dict:
    """What the user allows now, or a ToolError when AI is off."""
    allowed = ai.load(settings)
    if not allowed["enabled"]:
        raise ToolError(OFF)
    if channel == ASSIST and not allowed["assist"]:
        raise ToolError(f"Assist may not use E-Ink Studio. The user can allow it in {WHERE}.")
    return allowed


def available(settings: Settings, channel: str) -> list[Tool]:
    allowed = open_to(settings, channel)
    return [
        entry
        for entry in TOOLS.values()
        if (channel != ASSIST or entry.assist) and (not entry.needs or allowed["permissions"][entry.needs])
    ]


async def run(app, settings: Settings, channel: str, name: str, args: dict) -> Answer:
    """Do one tool call. Raises ToolError with a reason the AI can pass on."""
    allowed = open_to(settings, channel)
    entry = TOOLS.get(name)
    if entry is None or (channel == ASSIST and not entry.assist):
        raise ToolError("There is no such tool.")
    call = Call(app, settings, allowed)
    if entry.needs:
        call.need(entry.needs)
    _check(entry.schema, args, name)
    actor = activity.ACTOR.set("ai")
    try:
        answer = await entry.run(call, args)
    except ToolError:
        raise
    except Exception as err:
        _LOGGER.exception("The AI tool %s failed", name)
        raise ToolError("Something went wrong in the app. Its log says more.") from err
    finally:
        activity.ACTOR.reset(actor)
    if answer.did:
        ai.note_change(settings, channel, answer.did)
    return answer


def as_content(answer: Answer) -> list[dict]:
    content = [{"type": "text", "text": json.dumps(answer.data, ensure_ascii=False)}]
    if answer.image:
        data = base64.b64encode(answer.image).decode()
        content.append({"type": "image", "data": data, "mimeType": "image/png"})
    return content
