"""Built-in PicPak content layouts, drawn in the panel's four logical colours."""

from __future__ import annotations

import re
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from datetime import datetime
from math import isfinite
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import HEIGHT, WIDTH
from ..rain import PERIOD as RAIN_PERIOD
from .words import day_month, sensor_word, weekday, when as day_or_time, word


def _f(key: str, label: str, default: str, **extra: Any) -> dict:
    return {"key": key, "label": label, "default": default, **extra}


def _style(*fields: dict) -> list[dict]:
    """Fields shown in the editor's Style section."""
    return [{**field, "style": True} for field in fields]


_TYPE = (_f("typeface", "Typeface", "sans"), _f("weight", "Weight", "regular"))
_SCALE = (_f("scale", "Text size", "M"),)


def _header_style(colour: str) -> tuple[dict, ...]:
    return (_f("header_colour", "Header", colour), _f("header_text_colour", "Header text", "auto"))


_BODY = (_f("background_colour", "Background", "white"), _f("text_colour", "Text", "auto"))


def _design(id_: str, name: str, design: str, header: str, background: str, accent: str) -> dict:
    """A ready-made weather design: a layout with colours that suit it."""
    colours = {"header_colour": header, "background_colour": background, "accent_colour": accent}
    automatic = {"header_text_colour": "auto", "text_colour": "auto"}
    return {"id": id_, "name": name, "values": {"design": design, **colours, **automatic}}


# The first one is what a new weather item starts with. "auto" as header: the colour follows the weather.
WEATHER_DESIGNS = [
    _design("now", "Follows the weather", "now", "auto", "white", "yellow"),
    _design("poster", "Poster", "poster", "auto", "white", "yellow"),
    _design("curve", "Temperature line", "curve", "black", "white", "yellow"),
    _design("curve-night", "Night line", "curve", "red", "black", "red"),
    _design("cards", "Sunny cards", "cards", "black", "yellow", "white"),
    _design("cards-red", "Red cards", "cards", "white", "red", "white"),
    _design("bars", "Warm and cold", "bars", "yellow", "white", "yellow"),
    _design("classic", "Classic", "classic", "black", "white", "yellow"),
]

TEMPLATE_SPECS = (
    {
        "id": "photo",
        "name": "Photo",
        "description": "A photo fitted to the panel.",
        "needs_image": True,
        "type": "photo",
        "live": False,
        "fields": [],
    },
    {
        "id": "photo_clock",
        "name": "Photo + clock",
        "description": "A photo with a clock bar.",
        "needs_image": True,
        "type": "photo",
        "live": False,
        "fields": [_f("time", "Time", "12:34")],
    },
    {
        "id": "drawing",
        "name": "Drawing",
        "description": "Draw by hand in the four panel colours.",
        "needs_image": True,
        "type": "drawing",
        "live": False,
        "fields": [],
    },
    {
        "id": "weather_calendar",
        "name": "Weather + calendar",
        "description": "Weather and upcoming events.",
        "needs_image": False,
        "type": "agenda",
        "live": True,
        "fields": [
            _f("location", "Location", "Home"),
            _f("temperature", "Temperature", "18 °C"),
            _f("condition", "Weather", "Cloudy"),
            _f("events", "Events", "09:00  Coffee\n13:30  Walk", multiline=True),
            *_style(
                *_header_style("black"), *_BODY, _f("divider_colour", "Dividers", "none"), *_TYPE, *_SCALE
            ),
        ],
    },
    {
        "id": "notification",
        "name": "Notification",
        "description": "A short alert shown temporarily.",
        "needs_image": False,
        "type": "notification",
        "live": False,
        "fields": [
            _f("title", "Title", "New notification"),
            _f("subtitle", "Subtitle", "The front door is open."),
            *_style(*_header_style("red"), *_BODY, *_TYPE),
        ],
    },
    {
        "id": "energy",
        "name": "Energy",
        "description": "Energy use and target.",
        "needs_image": False,
        "type": "sensor",
        "live": True,
        "fields": [
            _f("usage", "Usage (kWh)", "6.4"),
            _f("target", "Daily target (kWh)", "10"),
            _f("date", "Date label", "Today"),
            *_style(*_BODY, _f("bar_colour", "Progress bar", "yellow"), *_TYPE),
        ],
    },
    {
        "id": "text",
        "name": "Text",
        "description": "Crisp typography on the e-ink panel.",
        "needs_image": False,
        "type": "text",
        "live": False,
        "fields": [
            _f("text", "Text", "A little note for the day.", multiline=True),
            *_style(
                _f("colour_scheme", "Colours", "black-white"),
                _f("typeface", "Typeface", "sans"),
                _f("weight", "Weight", "regular"),
                _f("size", "Size", "M"),
                _f("alignment", "Alignment", "center"),
            ),
        ],
    },
    {
        "id": "agenda",
        "name": "Agenda",
        "description": "Events from a Home Assistant calendar or ICS feed.",
        "needs_image": False,
        "type": "agenda",
        "live": True,
        "fields": [
            _f("source", "Events from", "manual"),
            _f("calendar", "Calendar title", "Agenda"),
            _f("calendar_entity_id", "Calendar entity ID", ""),
            _f("show", "Show", "today"),
            _f("events", "Events", "09:00  Coffee\n13:30  Walk", multiline=True),
            *_style(
                *_header_style("black"), *_BODY, _f("divider_colour", "Dividers", "none"), *_TYPE, *_SCALE
            ),
        ],
    },
    {
        "id": "weather",
        "name": "Weather",
        "description": "The weather now, with the rain of the next two hours, three hours, the day or the week.",
        "needs_image": False,
        "type": "weather",
        "live": True,
        "fields": [
            _f("weather_entity_id", "Weather entity ID", ""),
            _f("period", "Show", "day"),
            _f("location", "Title", "Weather"),
            _f("design", "Design", "classic"),  # what items from before there was a choice have
            *_style(
                *_header_style("black"),
                *_BODY,
                _f("accent_colour", "Accent", "yellow"),
                _f("warning_colour", "Severe weather", "red"),
                *_TYPE,
            ),
        ],
        "designs": WEATHER_DESIGNS,
    },
    {
        "id": "combo",
        "name": "Combination",
        "description": "Two items from your library on one screen.",
        "needs_image": False,
        "type": "combo",
        "live": False,
        "fields": [
            _f("first", "First item", ""),
            _f("second", "Second item", ""),
            _f("layout", "Placement", "side"),
            _f("split", "Sizes", "even"),
        ],
    },
    {
        "id": "weekly_menu",
        "name": "Weekly menu",
        "description": "A week of meals from a todo list, calendar, Obsidian note, or manual entry.",
        "needs_image": False,
        "type": "weekly_menu",
        "live": True,
        "fields": [
            _f("title", "Title", "Weekly menu"),
            _f("source", "Source", "manual"),
            _f("todo_entity_id", "To-do entity ID", ""),
            _f("calendar_entity_id", "Calendar entity ID", ""),
            _f("obsidian_note", "Screen note", ""),
            _f("highlight_today", "Highlight today", "true"),
            _f(
                "days",
                "Monday to Sunday",
                "Pasta\nSoup\nTacos\nCurry\nSalad\nPizza\nLeftovers",
                multiline=True,
            ),
            *_style(
                *_header_style("black"),
                *_BODY,
                _f("day_colour", "Day names", "auto"),
                _f("highlight_colour", "Today", "yellow"),
                _f("highlight_text_colour", "Today text", "auto"),
                _f("highlight_day_colour", "Today day name", "red"),
                _f("header_case", "Header letters", "upper"),
                *_TYPE,
            ),
        ],
    },
    {
        "id": "obsidian",
        "name": "Obsidian",
        "description": "A note from your Obsidian vault that says what to show and how.",
        "needs_image": False,
        "type": "obsidian",
        "live": True,
        # Only which note: its properties say the rest, so the look is changed in Obsidian.
        "fields": [_f("obsidian_note", "Screen note", "")],
    },
    {
        "id": "reminders",
        "name": "Reminders",
        "description": "Open items from a Home Assistant todo list.",
        "needs_image": False,
        "type": "reminders",
        "live": True,
        "fields": [
            _f("list", "List", "Shopping list"),
            _f("todo_entity_id", "To-do entity ID", ""),
            _f("items", "Items", "Milk\nBread\nApples", multiline=True),
            _f("show_max", "Show items", "6"),
            *_style(
                *_header_style("red"), *_BODY, _f("checkbox_colour", "Checkboxes", "auto"), *_TYPE, *_SCALE
            ),
        ],
    },
    {
        "id": "countdown",
        "name": "Countdown",
        "description": "The nights or days until a date.",
        "needs_image": False,
        "type": "countdown",
        "live": False,
        "fields": [
            _f("title", "What for", "Holiday"),
            _f("until", "Date", ""),
            _f("count", "Count", "nights"),
            *_style(*_BODY, _f("number_colour", "Number", "red"), *_TYPE),
        ],
    },
    {
        "id": "birthdays",
        "name": "Birthdays",
        "description": "The next birthdays, with the age when the year is known.",
        "needs_image": False,
        "type": "birthdays",
        "live": False,
        "fields": [
            _f("title", "Title", "Birthdays"),
            _f("people", "Names and dates", "Emma 12-03-2018\nNoah 4-7-2020\nGrandma 21-9", multiline=True),
            *_style(
                *_header_style("red"),
                *_BODY,
                _f("highlight_colour", "Birthday today", "yellow"),
                *_TYPE,
            ),
        ],
    },
    {
        "id": "waste",
        "name": "Waste collection",
        "description": "Which bin to put out, and when.",
        "needs_image": False,
        "type": "waste",
        "live": True,
        "fields": [
            _f("source", "Dates from", "manual"),
            _f("title", "Title", "Waste"),
            _f("calendar_entity_id", "Calendar entity ID", ""),
            _f("events", "Dates", "", multiline=True),
            *_style(*_header_style("black"), *_BODY, *_TYPE),
        ],
    },
    {
        "id": "prices",
        "name": "Electricity prices",
        "description": "The price of electricity through the day, and the cheapest hours.",
        "needs_image": False,
        "type": "prices",
        "live": True,
        "fields": [
            _f("entity_id", "Price sensor", ""),
            _f("title", "Title", "Electricity"),
            _f("cheap_hours", "Cheapest hours in a row", "3"),
            *_style(
                *_header_style("black"),
                *_BODY,
                _f("cheap_colour", "Cheapest hours", "yellow"),
                _f("dear_colour", "Highest price", "red"),
                *_TYPE,
            ),
        ],
    },
    {
        "id": "rooms",
        "name": "Room temperatures",
        "description": "The temperature of every room on one scale, and whether that is comfortable there.",
        "needs_image": False,
        "type": "rooms",
        "live": True,
        "fields": [
            _f("rooms", "Rooms", "", multiline=True),
            _f("outdoor", "Outside", ""),
            *_style(
                *_BODY,
                _f("zone_colour", "Comfortable", "yellow"),
                _f("warm_colour", "Too warm", "red"),
                _f("cold_colour", "Too cold", "black"),
                _f("typeface", "Typeface", "Outfit"),
                _f("weight", "Weight", "bold"),
            ),
        ],
    },
    {
        "id": "sensor",
        "name": "Sensor",
        "description": "A value from any Home Assistant entity.",
        "needs_image": False,
        "type": "sensor",
        "live": True,
        "fields": [
            _f("entity_id", "Entity", ""),
            _f("friendly_name", "Name", "Temperature"),
            _f("value", "Value", "21.4"),
            _f("unit", "Unit", "°C"),
            _f("subline", "Detail", "Living room"),
            _f("alert", "Red alert screen", "auto"),
            *_style(
                *_BODY,
                _f("value_colour", "Value", "auto"),
                _f("alert_colour", "Alert background", "red"),
                _f("alert_text_colour", "Alert text", "auto"),
                *_TYPE,
            ),
        ],
    },
)

_SPEC_BY_ID = {spec["id"]: spec for spec in TEMPLATE_SPECS}
_BLACK, _WHITE, _YELLOW, _RED = (0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)
_COLOURS = {"black": _BLACK, "white": _WHITE, "yellow": _YELLOW, "red": _RED}


def _colour(name: Any, default: tuple[int, int, int]) -> tuple[int, int, int]:
    return _COLOURS.get(str(name or "").strip().lower(), default)


def _text_on(background: tuple[int, int, int], name: Any = "auto") -> tuple[int, int, int]:
    """The chosen text colour, or with 'auto' the readable one: white on black/red, black on white/yellow."""
    if str(name or "auto") != "auto" and str(name).lower() in _COLOURS:
        return _COLOURS[str(name).lower()]
    return _WHITE if background in (_BLACK, _RED) else _BLACK


def _pair(
    value: Any, default: tuple[str, str] = ("black", "white")
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """'text-background' with any of the four panel colours, for example 'yellow-yellow'."""
    parts = str(value or "").lower().split("-", 1)
    text = parts[0] if parts and parts[0] in _COLOURS else default[0]
    background = parts[1] if len(parts) == 2 and parts[1] in _COLOURS else default[1]
    return _COLOURS[text], _COLOURS[background]


_STYLE: ContextVar[dict] = ContextVar("eink_studio_style", default=None)
_FONT_DIRS = (
    Path(__file__).with_name("fonts"),
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
)
_ALIASES = {
    "sans": ("Inter", "Roboto", "Open Sans", "DejaVu Sans", "Liberation Sans", "Arial"),
    "serif": ("Merriweather", "DejaVu Serif", "Liberation Serif", "Georgia", "Times New Roman"),
    "mono": ("JetBrains Mono", "DejaVu Sans Mono", "Liberation Mono", "Courier New"),
}


@lru_cache(maxsize=1)
def font_families() -> dict[str, dict]:
    """Font families installed in the image (and on a dev machine), with regular and bold files."""
    families: dict[str, dict] = {}
    for root in _FONT_DIRS:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in {".ttf", ".otf"}:
                continue
            try:
                font = ImageFont.truetype(str(path), 20)
                family, style = font.getname()
            except Exception:  # noqa: BLE001 - skip unreadable fonts
                continue
            if not family or any(word in family.lower() for word in ("nerd", "math", "symbol", "emoji")):
                continue
            style = (style or "").lower()
            if "italic" in style or "oblique" in style:
                continue
            try:
                variable = bool(font.get_variation_names())
            except Exception:  # noqa: BLE001 - not a variable font
                variable = False
            entry = families.setdefault(
                family, {"name": family, "regular": None, "bold": None, "variable": False}
            )
            if variable:
                entry["variable"] = True
                entry["regular"] = entry["regular"] or str(path)
            elif style in {"regular", "book", "roman", "normal", "medium"} and (
                not entry["regular"] or style == "regular"
            ):
                entry["regular"] = str(path)
            elif style == "bold":
                entry["bold"] = str(path)
    return {
        name: entry
        for name, entry in sorted(families.items(), key=lambda item: item[0].lower())
        if entry["regular"]
    }


def resolve_face(face: Any) -> str | None:
    """A family name for a stored typeface value; 'sans', 'serif' and 'mono' map to the best installed family."""
    families = font_families()
    face = str(face or "sans")
    if face in families:
        return face
    for name in _ALIASES.get(face.lower(), _ALIASES["sans"]):
        if name in families:
            return name
    return next(iter(families), None)


def font_catalog() -> dict:
    families = font_families()
    return {
        "families": [
            {"name": name, "bold": bool(entry["bold"] or entry["variable"])}
            for name, entry in families.items()
        ],
        "aliases": {alias: resolve_face(alias) for alias in _ALIASES},
    }


# Templates are laid out on 400×300. A bigger panel draws the same layout `scale` times larger, so text and
# lines stay sharp: coordinates, line widths and font sizes are multiplied, measurements divided back.
_RES: ContextVar[int] = ContextVar("eink_studio_template_scale", default=1)
# The layout size: 400×300 for a screen that hangs in landscape, 300×400 in portrait.
_DIMS: ContextVar[tuple[int, int]] = ContextVar("eink_studio_template_dims", default=(WIDTH, HEIGHT))


def _dims() -> tuple[int, int]:
    return _DIMS.get()


class _ScaledDraw:
    def __init__(self, draw: ImageDraw.ImageDraw, k: int):
        self._draw, self._k = draw, k

    def _xy(self, xy):
        return tuple(v * self._k for v in xy)

    def text(self, xy, text, *, fill=None, font=None, stroke_width=0, stroke_fill=None):
        self._draw.text(
            self._xy(xy),
            text,
            fill=fill,
            font=font,
            stroke_width=stroke_width * self._k,
            stroke_fill=stroke_fill,
        )

    def textlength(self, text, font=None):
        return self._draw.textlength(text, font=font) / self._k

    def textbbox(self, xy, text, font=None, **kwargs):
        return tuple(v / self._k for v in self._draw.textbbox(self._xy(xy), text, font=font, **kwargs))

    def rectangle(self, box, fill=None, outline=None, width=1):
        self._draw.rectangle(self._xy(box), fill=fill, outline=outline, width=width * self._k)

    def rounded_rectangle(self, box, radius=0, fill=None, outline=None, width=1):
        self._draw.rounded_rectangle(
            self._xy(box), radius * self._k, fill=fill, outline=outline, width=width * self._k
        )

    def line(self, xy, fill=None, width=1):
        self._draw.line(self._xy(xy), fill=fill, width=width * self._k)

    def polygon(self, points, fill=None):
        self._draw.polygon([self._xy(point) for point in points], fill=fill)

    def ellipse(self, box, fill=None, outline=None, width=1):
        self._draw.ellipse(self._xy(box), fill=fill, outline=outline, width=width * self._k)


def _size() -> tuple[int, int]:
    width, height = _dims()
    return width * _RES.get(), height * _RES.get()


def _new(colour) -> Image.Image:
    return Image.new("RGB", _size(), colour)


def _draw(image: Image.Image):
    k = _RES.get()
    return ImageDraw.Draw(image) if k == 1 else _ScaledDraw(ImageDraw.Draw(image), k)


@lru_cache(maxsize=512)
def _load_font(size: int, family: str | None, bold: bool):
    entry = font_families().get(family) if family else None
    if not entry:
        return ImageFont.load_default(size=size)
    font = ImageFont.truetype(entry["bold"] if bold and entry["bold"] else entry["regular"], size=size)
    font.faux_bold = bool(
        bold and not entry["bold"] and not entry["variable"]
    )  # no bold file: thicken the strokes
    if entry["variable"]:
        try:
            font.set_variation_by_name("Bold" if bold else "Regular")
        except Exception:  # noqa: BLE001 - instance names differ per font
            pass
    return font


def _font(size: int, face: str | None = None, bold: bool | None = None):
    style = _STYLE.get() or {"face": "sans", "bold": False, "scale": 1.0}
    family = resolve_face(face) if face else style["face"]
    return _load_font(max(6, int(size)) * _RES.get(), family, style["bold"] if bold is None else bold)


def _scaled(size: int) -> int:
    return max(8, int(round(size * (_STYLE.get() or {"face": "sans", "bold": False, "scale": 1.0})["scale"])))


def _put(draw: ImageDraw.ImageDraw, xy, text: str, font, fill) -> None:
    """Draw text; families without a bold file get bold as a one-pixel outline in the same colour."""
    faux = getattr(font, "faux_bold", False)
    draw.text(
        xy, text, fill=fill, font=font, stroke_width=1 if faux else 0, stroke_fill=fill if faux else None
    )


def _safe(value: Any, limit: int = 1000, *, lines: bool = False) -> str:
    """Only what can be drawn. A line break is a space, or stays one with `lines`."""
    rows = str(value or "").replace("\t", " ")[:limit].splitlines()
    return ("\n" if lines else " ").join("".join(char for char in row if char.isprintable()) for row in rows)


def _text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    value: Any,
    *,
    size: int = 20,
    fill=_BLACK,
    face: str | None = None,
) -> None:
    _put(draw, xy, _safe(value), _font(_scaled(size), face), fill)


def _wrap(draw: ImageDraw.ImageDraw, value: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in value.splitlines() or [""]:
        line = ""
        for part in paragraph.split():
            candidate = f"{line} {part}".strip()
            if line and draw.textlength(candidate, font=font) > max_width:
                lines.append(line)
                line = part
            else:
                line = candidate
        lines.append(line)
    return lines


def _ellipsize(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text.rstrip() + "…", font=font) > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


_LOW = 220  # a layout less high than this (half a screen) gets a slim header and fewer rows


def _bar() -> int:
    return 34 if _dims()[1] < _LOW else 56


def _header(draw: ImageDraw.ImageDraw, text: str, *, size: int = 22, fill=_WHITE) -> None:
    """Header text in the 56 px bar: one line down to size-4, then two smaller lines (16 px down to 13 px).
    The bar of a low layout has room for one line."""
    low = _bar() < 56
    size = 17 if low else size
    _fit(
        draw,
        text,
        (10, 2, _dims()[0] - 10, 32) if low else (16, 5, _dims()[0] - 16, 51),
        size=size,
        single_min=size - 4,
        wrap_size=16,
        min_size=13,
        fill=fill,
        max_lines=1 if low else 2,
        valign="middle",
        spacing=1.1,
    )


def _fit(
    draw: ImageDraw.ImageDraw,
    text: Any,
    box: tuple[int, int, int, int],
    *,
    size: int,
    min_size: int,
    fill=_BLACK,
    face: str | None = None,
    max_lines: int = 1,
    align: str = "left",
    valign: str = "top",
    spacing: float = 1.18,
    single_min: int | None = None,
    wrap_size: int | None = None,
    measure: bool = False,
) -> int:
    """Draw text inside box so it always fits.

    Order: one line from size down to single_min; then, if max_lines > 1, wrapped text from wrap_size
    down to min_size (so a second line also means smaller type); "…" only as a last resort.
    Without single_min/wrap_size it shrinks and wraps together (used for free text notes).
    Wrapped text keeps its own line breaks; when those do not fit it runs on, so that no words are lost.
    Returns the y coordinate below the last line; measure=True only measures."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    text = _safe(text, lines=True)
    one_line = " ".join(text.split())
    size = _scaled(size)
    single_min = _scaled(single_min) if single_min is not None else None
    wrap_size = min(_scaled(wrap_size), size) if wrap_size is not None else None
    min_size = min(min_size, wrap_size or size, single_min or size)

    def attempt(candidate: int, wrap: bool):
        font = _font(candidate, face)
        lines = _wrap(draw, text, font, width) if wrap else [one_line]
        line_height = int(candidate * spacing)
        if (
            len(lines) <= max_lines
            and candidate + line_height * (len(lines) - 1) <= height
            and all(draw.textlength(line, font=font) <= width for line in lines)
        ):
            return font, lines, line_height, candidate
        return None

    staged = single_min is not None or wrap_size is not None
    plan = (
        (
            [(c, False) for c in range(size, (single_min or size) - 1, -1)]
            + (
                [(c, True) for c in range(wrap_size or size, min_size - 1, -1)]
                if max_lines > 1
                else [(c, False) for c in range((single_min or size) - 1, min_size - 1, -1)]
            )
        )
        if staged
        else [(c, max_lines > 1) for c in range(size, min_size - 1, -1)]
    )
    chosen = next((result for result in (attempt(c, w) for c, w in plan) if result), None)
    if chosen is None and "\n" in text:
        text = one_line
        chosen = next((result for result in (attempt(c, w) for c, w in plan) if result), None)
    if chosen is None:
        font = _font(min_size, face)
        line_height = int(min_size * spacing)
        room = max(1, min(max_lines, 1 + max(0, height - min_size) // line_height))
        lines = _wrap(draw, text, font, width) if max_lines > 1 else [one_line]
        truncated = len(lines) > room
        lines = lines[:room]
        if truncated:
            lines[-1] = lines[-1] + " …"
        lines = [_ellipsize(draw, line, font, width) for line in lines]
        chosen = (font, lines, line_height, min_size)
    font, lines, line_height, used = chosen
    block = used + line_height * (len(lines) - 1)
    if measure:
        return y0 + block
    y = y0 + (height - block) // 2 if valign == "middle" else y1 - block if valign == "bottom" else y0
    for line in lines:
        line_width = draw.textlength(line, font=font)
        x = x0 if align == "left" else x1 - line_width if align == "right" else x0 + (width - line_width) / 2
        _put(draw, (int(x), int(y)), line, font, fill)
        y += line_height
    return int(y)


def create_template(
    template_id: str,
    values: dict[str, Any] | None = None,
    source: Image.Image | None = None,
    *,
    resolution: int = 1,
    portrait: bool = False,
    stale_since: str | None = None,
    layout: tuple[int, int] | None = None,
) -> Image.Image:
    """Return a 400×300 RGB canvas (times `resolution`) for the content type, in the item's own typeface and colours.

    `stale_since` (ISO time of the last update) makes room for a strip that says the content is old.
    `layout` is another size than a whole screen: the part an item gets in a combination."""
    values = values or {}
    scale = {"S": 0.86, "M": 1.0, "L": 1.16}.get(str(values.get("scale", "M")).upper(), 1.0)
    token = _STYLE.set(
        {
            "face": resolve_face(values.get("typeface", "sans")),
            "bold": str(values.get("weight", "regular")) == "bold",
            "scale": scale,
        }
    )
    res = _RES.set(max(1, int(resolution)))
    width, height = layout or ((HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT))
    dims = _DIMS.set((width, height - _STALE_HEIGHT if stale_since else height))
    try:
        if not stale_since:
            return _create(template_id, values, source)
        content = _create(template_id, {**values, "stale": True}, source)
        _DIMS.set((width, height))
        return _with_stale_strip(content, stale_since)
    finally:
        _DIMS.reset(dims)
        _RES.reset(res)
        _STYLE.reset(token)


_STALE_HEIGHT = 22  # px of the 400×300 layout


def _with_stale_strip(content: Image.Image, since: str) -> Image.Image:
    """The content with a black strip below it: "Not updated since 12 Dec, 14:32"."""
    width, height = _dims()
    canvas = _new(_BLACK)
    canvas.paste(content, (0, 0))
    draw = _draw(canvas)
    # White line: keeps the strip apart from black content.
    draw.rectangle((0, height - _STALE_HEIGHT, width, height - _STALE_HEIGHT), fill=_WHITE)
    moment = datetime.fromisoformat(since).astimezone()
    _fit(
        draw,
        word("Not updated since {}", f"{day_month(moment)}, {moment:%H:%M}"),
        (8, height - _STALE_HEIGHT + 1, width - 8, height),
        size=14,
        min_size=11,
        fill=_WHITE,
        align="center",
        valign="middle",
    )
    return canvas


def _sky(value: Any) -> str:
    return str(value or "").strip().lower()


def _cloud(draw, x: float, y: float, s: float, ink, paper) -> None:
    """A cloud in a box of s wide and about 0.6 s high: one ink shape with a smaller paper shape inside it."""
    line = max(1.5, s / 18)
    for grow, colour in ((0, ink), (line, paper)):
        for cx, cy, r in ((0.24, 0.40, 0.20), (0.50, 0.27, 0.27), (0.77, 0.39, 0.21)):
            box = (
                x + (cx - r) * s + grow,
                y + (cy - r) * s + grow,
                x + (cx + r) * s - grow,
                y + (cy + r) * s - grow,
            )
            draw.ellipse(box, fill=colour)
        draw.rectangle((x + 0.24 * s, y + 0.34 * s + grow, x + 0.77 * s, y + 0.60 * s - grow), fill=colour)


def _sun(draw, x: float, y: float, s: float, ink, fill=_YELLOW) -> None:
    c, r, line = s / 2, s * 0.27, max(1, round(s / 20))
    for dx, dy in (
        (1, 0),
        (0, 1),
        (-1, 0),
        (0, -1),
        (0.71, 0.71),
        (-0.71, 0.71),
        (0.71, -0.71),
        (-0.71, -0.71),
    ):
        a, b = s * 0.35, s * 0.48
        draw.line((x + c + dx * a, y + c + dy * a, x + c + dx * b, y + c + dy * b), fill=ink, width=line)
    draw.ellipse((x + c - r, y + c - r, x + c + r, y + c + r), fill=fill, outline=ink, width=line)


def _weather_icon(
    draw,
    sky: str,
    x: float,
    y: float,
    s: float,
    ink,
    paper,
    cloud=None,
    sun=_YELLOW,
    bolt=_YELLOW,
    moon=None,
    alarm=_RED,
) -> None:
    """Home Assistant's weather state as a drawing in the panel's own colours, in a square of s."""
    cloud = cloud or paper
    line = max(1, round(s / 18))
    if sky == "sunny":
        _sun(draw, x, y, s, ink, sun)
        return
    if sky == "clear-night":
        draw.ellipse((x + 0.18 * s, y + 0.14 * s, x + 0.86 * s, y + 0.82 * s), fill=moon or ink)
        draw.ellipse((x + 0.38 * s, y + 0.06 * s, x + 0.96 * s, y + 0.64 * s), fill=paper)
        return
    if sky in ("windy", "windy-variant"):
        for row, (left, right) in enumerate(((0.1, 0.8), (0.2, 0.95), (0.05, 0.65))):
            top = y + (0.3 + row * 0.2) * s
            draw.line((x + left * s, top, x + right * s, top), fill=ink, width=line + 1)
        return
    if sky == "fog":
        for row in range(4):
            top, shift = y + (0.24 + row * 0.17) * s, 0.08 * (row % 2)
            draw.line((x + (0.08 + shift) * s, top, x + (0.86 + shift) * s, top), fill=ink, width=line + 1)
        return
    if sky == "exceptional":
        draw.polygon(
            ((x + s / 2, y + 0.1 * s), (x + 0.94 * s, y + 0.86 * s), (x + 0.06 * s, y + 0.86 * s)), fill=alarm
        )
        mark = _text_on(alarm)
        draw.line((x + s / 2, y + 0.36 * s, x + s / 2, y + 0.62 * s), fill=mark, width=line + 1)
        draw.line((x + s / 2, y + 0.70 * s, x + s / 2, y + 0.77 * s), fill=mark, width=line + 1)
        return
    if sky == "partlycloudy":
        _sun(draw, x + 0.36 * s, y + 0.02 * s, s * 0.62, ink, sun)
        _cloud(draw, x, y + 0.32 * s, s * 0.86, ink, cloud)
        return
    falling = sky in ("rainy", "pouring", "snowy", "snowy-rainy", "hail", "lightning", "lightning-rainy")
    _cloud(draw, x, y + (0.06 if falling else 0.2) * s, s, ink, cloud)
    if not falling:  # cloudy, and anything we do not know
        return
    top = y + 0.72 * s
    if sky.startswith("lightning"):
        shape = (
            (0.56, 0.52),
            (0.36, 0.78),
            (0.49, 0.78),
            (0.42, 1.0),
            (0.68, 0.70),
            (0.54, 0.70),
            (0.64, 0.52),
        )
        points = tuple((x + px * s, y + py * s) for px, py in shape)
        draw.polygon(points, fill=bolt)
        for a, b in zip(points, points[1:] + points[:1]):
            draw.line((*a, *b), fill=ink, width=max(1, line // 2))
        places = (0.16, 0.82) if sky == "lightning-rainy" else ()
    else:
        places = (0.14, 0.34, 0.54, 0.74, 0.9) if sky == "pouring" else (0.22, 0.5, 0.78)
    for index, place in enumerate(places):
        if sky in ("snowy", "hail") or (sky == "snowy-rainy" and index % 2):
            r = 0.055 * s
            cx, cy = x + place * s, top + (0.16 if index % 2 else 0.06) * s
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ink)
        else:
            draw.line(
                (x + (place + 0.05) * s, top, x + (place - 0.05) * s, top + 0.22 * s), fill=ink, width=line
            )


def _forecast(value: Any) -> list[list[str]]:
    """Lines of "when|sky|temperature|low|rain|gusts", as the live source fills them in."""
    rows = [
        [part.strip() for part in line.split("|")] for line in str(value or "").splitlines() if "|" in line
    ]
    return [[day_or_time(row[0]), *(row + [""] * 6)[1:6]] for row in rows]


def _weather(draw, values: dict, ink, paper, header, header_ink, warn) -> None:
    W, H = _dims()  # noqa: N806
    bar, rows = _bar(), _forecast(values.get("forecast"))
    from .weather import _step_icon, is_severe, said

    def icon(row, x: float, y: float, size: float) -> None:
        if warn and is_severe(row):
            _step_icon(draw, row, x, y, size, paper, warn)
        else:
            _weather_icon(draw, _sky(row[1]), x, y, size, ink, paper)

    now = " ".join(
        part for part in (_safe(values.get("temperature"), 12), _condition(values.get("condition"))) if part
    )
    place = _safe(word(values.get("location") or "Weather"), 80)
    draw.rectangle((0, 0, W, bar), fill=header)
    top = bar + 6
    if H < _LOW:  # no room for the weather now on its own
        _header(draw, f"{place} · {now}" if now else place, fill=header_ink)
    else:
        _header(draw, place, fill=header_ink)
        _weather_icon(draw, _sky(values.get("condition")), 16, top + 2, 54, ink, paper)
        _fit(draw, values.get("temperature", ""), (82, top, W - 12, top + 38), size=36, min_size=16, fill=ink)
        _fit(
            draw,
            said(values, rows, W < 340),
            (82, top + 38, W - 12, top + 60),
            size=17,
            min_size=11,
            fill=ink,
        )
        top += 66
        draw.line((0, top - 2, W, top - 2), fill=ink, width=1)
    if not rows:
        _fit(draw, word("No forecast yet"), (16, top + 6, W - 16, H - 6), size=18, min_size=12, fill=ink)
        return
    room, count = H - top - 2, len(rows)
    if count <= 3:
        columns = count
    elif count > 7:  # a day in steps of three hours
        columns = 4 if W >= 280 and room >= 140 else count if W >= 45 * count else 0
    else:
        columns = 0 if room >= 20 * count or W < 45 * count else count
    if columns:
        lines = -(-count // columns)
        width, height = W / columns, room / lines
        for index, row in enumerate(rows):
            when, _, warm, low, rain, _ = row
            x, y = width * (index % columns), top + height * (index // columns)
            small = height < 100
            text, extra = (13, 11) if small else (18, 15)
            size = min(width - 12, height - 2 * (text + 3) - (extra + 3) - 5, 76)
            _fit(
                draw,
                when,
                (int(x + 2), int(y), int(x + width - 2), int(y + text + 3)),
                size=text,
                min_size=9,
                fill=ink,
                align="center",
            )
            icon(row, x + (width - size) / 2, y + text + 4, size)
            y += text + 5 + size
            degrees = f"{warm} / {low}" if low and width >= 70 else warm
            _fit(
                draw,
                degrees,
                (int(x + 2), int(y), int(x + width - 2), int(y + text + 3)),
                size=text,
                min_size=9,
                fill=ink,
                align="center",
            )
            _fit(
                draw,
                rain,
                (int(x + 2), int(y + text + 2), int(x + width - 2), int(y + text + extra + 4)),
                size=extra,
                min_size=8,
                fill=ink,
                align="center",
            )
        return
    height = min(34, room // min(count, max(1, room // 20)))
    for index, row in enumerate(rows[: room // height]):
        when, _, warm, low, rain, _ = row
        y = top + index * height
        text, size = min(18, height - 5), height - 3
        wide = W >= 280
        middle = dict(size=text, min_size=9, fill=ink, valign="middle")
        x = 90 if wide else 54
        _fit(draw, when, (14 if wide else 8, y, x - 4, y + height), **middle)
        icon(row, x, y + 1, size)
        end = W - (104 if wide else 8)
        _fit(draw, f"{warm} / {low}" if low else warm, (x + size + 8, y, end, y + height), **middle)
        if wide:
            _fit(draw, rain, (end + 4, y, W - 14, y + height), align="right", **middle)


def _ink(values: dict, key: str, background: tuple[int, int, int]) -> tuple[int, int, int]:
    return _text_on(background, values.get(key, "auto"))


def _fit_drawing(source: Image.Image, size: tuple[int, int]) -> Image.Image:
    """A drawing at `size`. Same shape: scaled. Other shape (a portrait sheet on a landscape screen, or the
    other way round): the whole drawing, centred on its own background colour, so nothing is cut off."""
    source = source.convert("RGB")
    width, height = size
    if abs(source.width / source.height - width / height) < 0.02:
        return source.resize(size, Image.Resampling.LANCZOS)
    # The background: the colour most of the sheet's edge has.
    w, h = source.width - 1, source.height - 1
    border = [source.getpixel((w * i // 39, y)) for i in range(40) for y in (0, h)]
    border += [source.getpixel((x, h * i // 39)) for i in range(40) for x in (0, w)]
    canvas = Image.new("RGB", size, max(set(border), key=border.count))
    fitted = ImageOps.contain(source, size, Image.Resampling.LANCZOS)
    canvas.paste(fitted, ((width - fitted.width) // 2, (height - fitted.height) // 2))
    return canvas


def _create(template_id: str, values: dict[str, Any], source: Image.Image | None) -> Image.Image:
    if template_id not in _SPEC_BY_ID:
        raise ValueError(f"Unknown template: {template_id}")
    spec = _SPEC_BY_ID[template_id]
    W, H = _dims()  # noqa: N806 - the layout size, like W and H
    if spec["needs_image"] and source is None:
        raise ValueError("This template requires an image")
    if template_id == "drawing":
        return _fit_drawing(source, _size())
    if template_id == "photo":
        return ImageOps.fit(source.convert("RGB"), _size(), Image.Resampling.LANCZOS)
    if template_id == "photo_clock":
        image = ImageOps.fit(source.convert("RGB"), _size(), Image.Resampling.LANCZOS)
        draw = _draw(image)
        draw.rectangle((0, H - 64, W, H), fill=_BLACK)
        _fit(
            draw, values.get("time", "12:34"), (22, H - 54, W - 22, H - 10), size=34, min_size=16, fill=_WHITE
        )
        return image

    from . import dates  # these draw with the helpers in this file
    from .weather import draw_weather, is_warned, mood, warning_ink

    background = _colour(values.get("background_colour"), _WHITE)
    canvas = _new(background)
    draw = _draw(canvas)
    ink = _ink(values, "text_colour", background)

    if template_id == "text":
        size = {"S": 30, "M": 42, "L": 58, "XL": 80}.get(str(values.get("size", "M")).upper(), 42)
        fg, bg = _pair(values.get("colour_scheme", "black-white"))
        canvas = _new(bg)
        _fit(
            _draw(canvas),
            _safe(values.get("text", ""), 400, lines=True),
            (18, 18, W - 18, H - 18),
            size=size,
            min_size=14,
            fill=fg,
            max_lines=12,
            align=str(values.get("alignment", "center")),
            valign="middle",
        )
        return canvas

    header = _colour(
        values.get("header_colour"),
        _RED if template_id in {"birthdays", "notification", "reminders"} else _BLACK,
    )
    if template_id == "weather" and values.get("header_colour") == "auto":
        header = mood(_sky(values.get("condition")))
    header_ink = _ink(values, "header_text_colour", header)

    if template_id == "weather":
        if _RES.get() == 1:
            draw.fontmode = "1"  # whole pixels: smoothed thin strokes, as in a small 1, drop out in four inks
        design, rows = str(values.get("design") or "classic"), _forecast(values.get("forecast"))
        accent = _colour(values.get("accent_colour"), _YELLOW)
        # A header that is already in the warning colour would not warn; one that follows the weather would.
        taken = [background, *([] if values.get("header_colour") == "auto" else [header])]
        warn = warning_ink(values.get("warning_colour"), *taken, *([accent] if design == "cards" else []))
        raining = values.get("period") == RAIN_PERIOD
        if raining:
            from .rain import draw_rain, pours

            rows = []
        if warn and (is_warned(values, rows) or (raining and pours(values.get("rain")))):
            header, header_ink = warn, _text_on(warn)
        if raining:
            draw_rain(draw, values, ink, background, header, header_ink, accent)
            return canvas
        if draw_weather(draw, design, values, rows, ink, background, header, header_ink, accent, warn):
            return canvas
        _weather(draw, values, ink, background, header, header_ink, warn)
        return canvas

    if template_id == "obsidian":
        from .obsidian import draw_note  # it draws with the helpers in this file

        draw_note(draw, values, ink, header, header_ink)
        return canvas

    if template_id == "countdown":
        dates.draw_countdown(draw, values, ink, background)
        return canvas
    if template_id == "rooms":
        from .rooms import draw_rooms

        draw_rooms(draw, values, ink, background)
        return canvas
    if template_id in {"birthdays", "waste", "prices"}:
        paint = {"birthdays": dates.draw_birthdays, "waste": dates.draw_waste, "prices": dates.draw_prices}
        paint[template_id](draw, values, ink, background, header, header_ink)
        return canvas

    if template_id in {"agenda", "weather_calendar"}:
        draw.rectangle((0, 0, W, _bar()), fill=header)
        if template_id == "weather_calendar":
            parts = (
                _safe(word(values.get("location", "Home")), 80),
                _safe(values.get("temperature", "18 °C"), 12),
                _condition(values.get("condition", "Cloudy")),
            )
            _header(draw, " · ".join(part for part in parts if part), size=21, fill=header_ink)
        else:
            now = datetime.now()
            _header(
                draw,
                f"{weekday(now.weekday())} · {day_month(now)}  {word(values.get('calendar', 'Agenda'))}",
                fill=header_ink,
            )
        divider = values.get("divider_colour", "none")
        divider_fill = None if divider in (None, "", "none") else _colour(divider, ink)
        events = [line for line in str(values.get("events", "")).splitlines() if line.strip()]
        # The source may already have left events out; its last line then says how many.
        left_out = re.fullmatch(r"\+(\d+) more", events[-1].strip()) if events else None
        if left_out:
            events.pop()
        hidden = int(left_out[1]) if left_out else 0
        events = [word(event.strip()) if event.strip() == "No events" else event for event in events]
        row = dict(size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2, fill=ink)
        boxes, y = [], _bar() + 10
        for event in events:
            bottom = _fit(draw, event, (18, y, W - 18, H), measure=True, **row)
            boxes.append((y, bottom))
            y = bottom + 6
        if hidden or (boxes and boxes[-1][1] > H - 6):
            # Not everything fits: keep the last line free to say how many are missing.
            fitting = [box for box in boxes if box[1] <= H - 26]
            hidden += len(boxes) - len(fitting)
            boxes = fitting
            _text(draw, (18, H - 22), word("+{} more", hidden), size=14, fill=ink)
        for index, (event, (top, bottom)) in enumerate(zip(events, boxes)):
            if divider_fill and index:
                draw.line((18, top - 3, W - 18, top - 3), fill=divider_fill, width=1)
            _fit(draw, event, (18, top, W - 18, bottom), **row)
        return canvas

    if template_id == "weekly_menu":
        bar = _bar()
        draw.rectangle((0, 0, W, bar), fill=header)
        week = word("week {}", datetime.now().isocalendar().week)
        title = f"{word(values.get('title') or 'Weekly menu')} · {week}"
        _header(
            draw, title.upper() if values.get("header_case", "upper") == "upper" else title, fill=header_ink
        )
        days = [weekday(index).upper() for index in range(7)]
        meals = str(values.get("days", "")).splitlines()
        today = datetime.now().weekday()
        highlight = _colour(values.get("highlight_colour"), _YELLOW)
        # A low layout shows the days that fit, from today on.
        count = min(7, max(1, (H - bar - 2) // 24))
        first = min(today, 7 - count)
        row_height = (H - bar - 2) // count
        meal_x = 92 if W >= 280 else 58
        for index, day in list(enumerate(days))[first : first + count]:
            y = bar + 2 + (index - first) * row_height
            is_today = values.get("highlight_today", "true") in (True, "true", "yes", "1") and index == today
            if is_today:
                draw.rectangle((0, y, W, y + row_height - 1), fill=highlight)
            row_ink = _ink(values, "highlight_text_colour", highlight) if is_today else ink
            day_ink = (
                _text_on(highlight, values.get("highlight_day_colour", "red"))
                if is_today
                else (
                    ink
                    if values.get("day_colour", "auto") == "auto"
                    else _colour(values.get("day_colour"), ink)
                )
            )
            _text(
                draw,
                (16 if W >= 280 else 8, y + (row_height - 20) // 2),
                day,
                size=17,
                fill=day_ink,
            )
            _fit(
                draw,
                meals[index] if index < len(meals) else "—",
                (meal_x, y + 2, W - 14 if W >= 280 else W - 6, y + row_height - 2),
                size=18,
                single_min=17,
                wrap_size=14,
                min_size=12,
                max_lines=2,
                valign="middle",
                spacing=1.1,
                fill=row_ink,
            )
        return canvas

    if template_id == "reminders":
        draw.rectangle((0, 0, W, _bar()), fill=header)
        _header(draw, word(str(values.get("list", "Reminders"))), fill=header_ink)
        items = [line for line in str(values.get("items", "")).splitlines() if line.strip()]
        items = [word(item) if item == "Nothing on this list" else item for item in items]
        try:
            limit = max(1, min(8, int(values.get("show_max", 6))))
        except (TypeError, ValueError):
            limit = 6
        box_ink = (
            ink
            if values.get("checkbox_colour", "auto") == "auto"
            else _colour(values.get("checkbox_colour"), ink)
        )
        row = dict(size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2, fill=ink)
        y = _bar() + 16 if _bar() == 56 else _bar() + 8
        for index, item in enumerate(items[:limit]):
            height = _fit(draw, item, (50, y, W - 18, H), measure=True, **row) - y
            last = index == len(items) - 1
            if y + height > H - (8 if last else 28):  # keep room to say how many are missing
                _text(draw, (50, H - 24), word("+{} more", len(items) - index), size=14, fill=ink)
                break
            draw.rectangle((18, y + 2, 37, y + 21), outline=box_ink, width=2)
            _fit(draw, item, (50, y, W - 18, y + height), **row)
            y += height + 12
        if not items:
            _text(draw, (18, y + 18 if _bar() == 56 else y), word("No open items"), size=20, fill=ink)
        return canvas

    if template_id in {"sensor", "energy"}:
        truthy = (True, "true", "yes", "1")
        alert = values.get("alert") in truthy or (
            values.get("alert") in (None, "", "auto") and values.get("alert_active") in truthy
        )
        if alert:
            background = _colour(values.get("alert_colour"), _RED)
            canvas = _new(background)
            draw = _draw(canvas)
            ink = _ink(values, "alert_text_colour", background)
        fg = ink
        if str(values.get("entity_id", "")).startswith("binary_sensor."):
            values = {**values, "value": sensor_word(values.get("value", "—"))}
        if template_id == "energy":
            usage = _positive_number(values.get("usage", 0), "usage")
            target = _positive_number(values.get("target", 1), "daily target")
            if target == 0:
                raise ValueError("Daily target must be greater than zero")
            progress = min(1.0, usage / target)
            dy = (H - 300) // 2
            _fit(
                draw,
                word(values.get("date", "Today")),
                (20, 32 + dy, W - 20, 62 + dy),
                size=22,
                min_size=13,
                fill=fg,
            )
            _fit(draw, f"{usage:g} kWh", (20, 88 + dy, W - 20, 138 + dy), size=42, min_size=20, fill=fg)
            _fit(
                draw,
                word("of {} kWh daily target", f"{target:g}"),
                (20, 142 + dy, W - 20, 166 + dy),
                size=18,
                min_size=12,
                fill=fg,
            )
            draw.rectangle((20, 192 + dy, W - 20, 234 + dy), outline=fg, width=3)
            fill_width = int((W - 48) * progress)
            if fill_width:
                draw.rectangle(
                    (24, 196 + dy, 24 + fill_width, 230 + dy), fill=_colour(values.get("bar_colour"), _YELLOW)
                )
            _fit(
                draw,
                word("{}% of daily target", round(progress * 100)),
                (20, 252 + dy, W - 20, 276 + dy),
                size=18,
                min_size=12,
                fill=fg,
            )
            return canvas
        dy = (H - 300) // 2
        value_ink = (
            fg
            if alert or values.get("value_colour", "auto") == "auto"
            else _colour(values.get("value_colour"), fg)
        )
        if H < 260:
            # Part of a screen: name, value with its unit, detail.
            reading = " ".join(_safe(values.get(key, ""), 60) for key in ("value", "unit")).strip() or "—"
            third = H // 4
            _fit(
                draw,
                word(values.get("friendly_name", "Sensor")),
                (14, 10, W - 14, third + 6),
                size=22,
                min_size=12,
                fill=fg,
            )
            _fit(
                draw,
                reading,
                (14, third + 8, W - 14, H - third),
                size=52,
                min_size=18,
                fill=value_ink,
                valign="middle",
            )
            _fit(
                draw,
                values.get("subline", ""),
                (14, H - third + 4, W - 14, H - 8),
                size=17,
                min_size=11,
                fill=fg,
            )
            return canvas
        _fit(
            draw,
            word(values.get("friendly_name", "Sensor")),
            (20, 22 + dy, W - 20, 80 + dy),
            size=24,
            single_min=21,
            wrap_size=19,
            min_size=15,
            fill=fg,
            max_lines=2,
        )
        _fit(
            draw,
            values.get("value", "—"),
            (20, 88 + dy, W - 20, 162 + dy),
            size=62,
            min_size=26,
            fill=value_ink,
        )
        _fit(
            draw,
            values.get("unit", ""),
            (24, 172 + dy, W - 20, 206 + dy),
            size=28,
            min_size=16,
            fill=value_ink,
        )
        _fit(draw, values.get("subline", ""), (22, 230 + dy, W - 20, 260 + dy), size=18, min_size=12, fill=fg)
        if not values.get("stale"):  # the strip below gives the time
            _text(draw, (22, 270 + dy), word("Updated {}", f"{datetime.now():%H:%M}"), size=14, fill=fg)
        return canvas

    if template_id == "notification":
        since = _moment(values.get("about_at"))
        draw.rectangle((0, 0, W, 72), fill=header)
        draw.ellipse((18, 18, 54, 54), fill=header_ink)
        _text(draw, (30, 21), "!", size=25, fill=header)
        _text(draw, (68, 23), word("Notification").upper(), size=22, fill=header_ink)
        _fit(
            draw,
            word(_about(values.get("title", "Notification"), values)),
            (18, 88, W - 18, H - 96),
            size=34,
            min_size=16,
            max_lines=4,
            fill=ink,
        )
        _fit(
            draw,
            _about(values.get("subtitle", values.get("message", "")), values),
            (18, H - 86, W - 18, H - 38),
            size=18,
            min_size=12,
            max_lines=2,
            fill=ink,
        )
        # One that waits for someone can be from yesterday, so it says the day too.
        said = f"{weekday(since.weekday())} {since:%H:%M}" if since else f"{datetime.now():%H:%M}"
        _text(draw, (18, H - 30), said, size=16, fill=ink)
        return canvas

    raise ValueError(f"Template not implemented yet: {template_id}")


def _about(text: Any, values: dict) -> str:
    """The text of a message with {name} and {value} filled in: what the rule that shows it is about."""
    text = str(text or "")
    for key in ("name", "value"):
        if values.get(f"about_{key}"):
            text = text.replace(f"{{{key}}}", str(values[f"about_{key}"]))
    return text


def _moment(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


# Home Assistant's weather states that do not read as words.
_CONDITIONS = {
    "clear-night": "Clear",
    "exceptional": "Severe weather",
    "lightning": "Thunderstorm",
    "lightning-rainy": "Thunderstorm",
    "partlycloudy": "Partly cloudy",
    "pouring": "Heavy rain",
    "snowy-rainy": "Sleet",
    "windy-variant": "Windy",
    "unavailable": "",
    "unknown": "",
}


def _condition(value: Any) -> str:
    text = _safe(value, 40).strip()
    return word(_CONDITIONS.get(text.lower(), text[:1].upper() + text[1:]))


def _positive_number(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{label.capitalize()} must be a number") from err
    if not isfinite(number) or number < 0:
        raise ValueError(f"{label.capitalize()} must be a finite, non-negative number")
    return number
