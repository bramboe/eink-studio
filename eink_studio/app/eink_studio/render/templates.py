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
        "id": "weekly_menu",
        "name": "Weekly menu",
        "description": "A week of meals from a todo list, calendar, or manual entry.",
        "needs_image": False,
        "type": "weekly_menu",
        "live": True,
        "fields": [
            _f("title", "Title", "Weekly menu"),
            _f("source", "Source", "manual"),
            _f("todo_entity_id", "To-do entity ID", ""),
            _f("calendar_entity_id", "Calendar entity ID", ""),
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

    def line(self, xy, fill=None, width=1):
        self._draw.line(self._xy(xy), fill=fill, width=width * self._k)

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


def _safe(value: Any, limit: int = 1000) -> str:
    text = str(value or "").replace("\t", " ")[:limit]
    return "".join(char for char in text if char.isprintable())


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
        for word in paragraph.split():
            candidate = f"{line} {word}".strip()
            if line and draw.textlength(candidate, font=font) > max_width:
                lines.append(line)
                line = word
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


def _header(draw: ImageDraw.ImageDraw, text: str, *, size: int = 22, fill=_WHITE) -> None:
    """Header text in the 56 px bar: one line down to size-4, then two smaller lines (16 px down to 13 px)."""
    _fit(
        draw,
        text,
        (16, 5, _dims()[0] - 16, 51),
        size=size,
        single_min=size - 4,
        wrap_size=16,
        min_size=13,
        fill=fill,
        max_lines=2,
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
    Returns the y coordinate below the last line; measure=True only measures."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    text = _safe(text)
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
) -> Image.Image:
    """Return a 400×300 RGB canvas (times `resolution`) for the content type, in the item's own typeface and colours.

    `stale_since` (ISO time of the last update) makes room for a strip that says the content is old."""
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
    width, height = (HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT)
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
        f"Not updated since {moment.day} {moment.strftime('%b, %H:%M')}",
        (8, height - _STALE_HEIGHT + 1, width - 8, height),
        size=14,
        min_size=11,
        fill=_WHITE,
        align="center",
        valign="middle",
    )
    return canvas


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
            _safe(values.get("text", ""), 400),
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
        values.get("header_colour"), _RED if template_id in {"reminders", "notification"} else _BLACK
    )
    header_ink = _ink(values, "header_text_colour", header)

    if template_id in {"agenda", "weather_calendar"}:
        draw.rectangle((0, 0, W, 56), fill=header)
        if template_id == "weather_calendar":
            parts = (
                _safe(values.get("location", "Home"), 80),
                _safe(values.get("temperature", "18 °C"), 12),
                _condition(values.get("condition", "Cloudy")),
            )
            _header(draw, " · ".join(part for part in parts if part), size=21, fill=header_ink)
        else:
            _header(
                draw,
                f"{datetime.now().strftime('%a · %d %b')}  {values.get('calendar', 'Agenda')}",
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
        row = dict(size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2, fill=ink)
        boxes, y = [], 66
        for event in events:
            bottom = _fit(draw, event, (18, y, W - 18, H), measure=True, **row)
            boxes.append((y, bottom))
            y = bottom + 6
        if hidden or (boxes and boxes[-1][1] > H - 6):
            # Not everything fits: keep the last line free to say how many are missing.
            fitting = [box for box in boxes if box[1] <= H - 26]
            hidden += len(boxes) - len(fitting)
            boxes = fitting
            _text(draw, (18, H - 22), f"+{hidden} more", size=14, fill=ink)
        for index, (event, (top, bottom)) in enumerate(zip(events, boxes)):
            if divider_fill and index:
                draw.line((18, top - 3, W - 18, top - 3), fill=divider_fill, width=1)
            _fit(draw, event, (18, top, W - 18, bottom), **row)
        return canvas

    if template_id == "weekly_menu":
        draw.rectangle((0, 0, W, 56), fill=header)
        title = f"{values.get('title') or 'Weekly menu'} · week {datetime.now().isocalendar().week}"
        _header(
            draw, title.upper() if values.get("header_case", "upper") == "upper" else title, fill=header_ink
        )
        days = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
        meals = str(values.get("days", "")).splitlines()
        today = datetime.now().weekday()
        highlight = _colour(values.get("highlight_colour"), _YELLOW)
        row_height = (H - 58) // 7
        for index, day in enumerate(days):
            y = 58 + index * row_height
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
            _text(draw, (16, y + (row_height - 20) // 2), day, size=17, fill=day_ink)
            _fit(
                draw,
                meals[index] if index < len(meals) else "—",
                (92, y + 2, W - 14, y + row_height - 2),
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
        draw.rectangle((0, 0, W, 56), fill=header)
        _header(draw, str(values.get("list", "Reminders")), fill=header_ink)
        items = [line for line in str(values.get("items", "")).splitlines() if line.strip()]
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
        y = 72
        for index, item in enumerate(items[:limit]):
            height = _fit(draw, item, (50, y, W - 18, H), measure=True, **row) - y
            if y + height > H - 8:
                _text(draw, (50, H - 24), f"+{len(items) - index} more", size=14, fill=ink)
                break
            draw.rectangle((18, y + 2, 37, y + 21), outline=box_ink, width=2)
            _fit(draw, item, (50, y, W - 18, y + height), **row)
            y += height + 12
        if not items:
            _text(draw, (18, 90), "No open items", size=20, fill=ink)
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
        if template_id == "energy":
            usage = _positive_number(values.get("usage", 0), "usage")
            target = _positive_number(values.get("target", 1), "daily target")
            if target == 0:
                raise ValueError("Daily target must be greater than zero")
            progress = min(1.0, usage / target)
            dy = (H - 300) // 2
            _fit(
                draw,
                values.get("date", "Today"),
                (20, 32 + dy, W - 20, 62 + dy),
                size=22,
                min_size=13,
                fill=fg,
            )
            _fit(draw, f"{usage:g} kWh", (20, 88 + dy, W - 20, 138 + dy), size=42, min_size=20, fill=fg)
            _fit(
                draw,
                f"of {target:g} kWh daily target",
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
                f"{round(progress * 100)}% of daily target",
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
        _fit(
            draw,
            values.get("friendly_name", "Sensor"),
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
            _text(draw, (22, 270 + dy), f"Updated {datetime.now().strftime('%H:%M')}", size=14, fill=fg)
        return canvas

    if template_id == "notification":
        draw.rectangle((0, 0, W, 72), fill=header)
        draw.ellipse((18, 18, 54, 54), fill=header_ink)
        _text(draw, (30, 21), "!", size=25, fill=header)
        _text(draw, (68, 23), "NOTIFICATION", size=22, fill=header_ink)
        _fit(
            draw,
            values.get("title", "Notification"),
            (18, 88, W - 18, H - 96),
            size=34,
            min_size=16,
            max_lines=4,
            fill=ink,
        )
        _fit(
            draw,
            values.get("subtitle", values.get("message", "")),
            (18, H - 86, W - 18, H - 38),
            size=18,
            min_size=12,
            max_lines=2,
            fill=ink,
        )
        _text(draw, (18, H - 30), datetime.now().strftime("%H:%M"), size=16, fill=ink)
        return canvas

    raise ValueError(f"Template not implemented yet: {template_id}")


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
    return _CONDITIONS.get(text.lower(), text[:1].upper() + text[1:])


def _positive_number(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{label.capitalize()} must be a number") from err
    if not isfinite(number) or number < 0:
        raise ValueError(f"{label.capitalize()} must be a finite, non-negative number")
    return number
