"""Built-in PicPak content layouts, drawn in the panel's four logical colours."""

from __future__ import annotations

from functools import lru_cache

from datetime import datetime
from math import isfinite
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import HEIGHT, WIDTH

TEMPLATE_SPECS = (
    {"id": "photo", "name": "Photo", "description": "A photo fitted to the panel.", "needs_image": True, "type": "photo", "live": False, "fields": []},
    {"id": "photo_clock", "name": "Photo + clock", "description": "A photo with a clock bar.", "needs_image": True, "type": "photo", "live": False, "fields": [{"key": "time", "label": "Time", "default": "12:34"}]},
    {"id": "weather_calendar", "name": "Weather + calendar", "description": "Weather and upcoming events.", "needs_image": False, "type": "agenda", "live": True, "fields": [
        {"key": "location", "label": "Location", "default": "Home"}, {"key": "temperature", "label": "Temperature", "default": "18 °C"},
        {"key": "condition", "label": "Weather", "default": "Cloudy"}, {"key": "events", "label": "Events", "default": "09:00  Coffee\n13:30  Walk", "multiline": True},
    ]},
    {"id": "notification", "name": "Notification", "description": "A short alert shown temporarily.", "needs_image": False, "type": "notification", "live": False, "fields": [
        {"key": "title", "label": "Title", "default": "New notification"}, {"key": "subtitle", "label": "Subtitle", "default": "The front door is open."},
    ]},
    {"id": "energy", "name": "Energy", "description": "Energy use and target.", "needs_image": False, "type": "sensor", "live": True, "fields": [
        {"key": "usage", "label": "Usage (kWh)", "default": "6.4"}, {"key": "target", "label": "Daily target (kWh)", "default": "10"}, {"key": "date", "label": "Date label", "default": "Today"},
    ]},
    {"id": "text", "name": "Text", "description": "Crisp typography on the e-ink panel.", "needs_image": False, "type": "text", "live": False, "fields": [
        {"key": "text", "label": "Text", "default": "A little note for the day.", "multiline": True}, {"key": "typeface", "label": "Typeface", "default": "sans"},
        {"key": "size", "label": "Size", "default": "M"}, {"key": "alignment", "label": "Alignment", "default": "center"}, {"key": "colour_scheme", "label": "Colours", "default": "black-white"},
    ]},
    {"id": "agenda", "name": "Agenda", "description": "Events from a Home Assistant calendar or ICS feed.", "needs_image": False, "type": "agenda", "live": True, "fields": [
        {"key": "calendar", "label": "Calendar title", "default": "Agenda"}, {"key": "calendar_entity_id", "label": "Calendar entity ID", "default": ""}, {"key": "show", "label": "Show", "default": "today"}, {"key": "header_colour", "label": "Header", "default": "black"}, {"key": "header_text_colour", "label": "Header text", "default": "auto"},
        {"key": "events", "label": "Events", "default": "09:00  Coffee\n13:30  Walk", "multiline": True},
    ]},
    {"id": "weekly_menu", "name": "Weekly menu", "description": "A week of meals from a todo list, calendar, or manual entry.", "needs_image": False, "type": "weekly_menu", "live": True, "fields": [
        {"key": "source", "label": "Source", "default": "manual"}, {"key": "todo_entity_id", "label": "To-do entity ID", "default": ""}, {"key": "calendar_entity_id", "label": "Calendar entity ID", "default": ""}, {"key": "highlight_today", "label": "Highlight today", "default": "true"}, {"key": "header_colour", "label": "Header", "default": "black"}, {"key": "header_text_colour", "label": "Header text", "default": "auto"}, {"key": "days", "label": "Monday to Sunday", "default": "Pasta\nSoup\nTacos\nCurry\nSalad\nPizza\nLeftovers", "multiline": True},
    ]},
    {"id": "reminders", "name": "Reminders", "description": "Open items from a Home Assistant todo list.", "needs_image": False, "type": "reminders", "live": True, "fields": [
        {"key": "list", "label": "List", "default": "Shopping list"}, {"key": "todo_entity_id", "label": "To-do entity ID", "default": ""}, {"key": "items", "label": "Items", "default": "Milk\nBread\nApples", "multiline": True}, {"key": "show_max", "label": "Show items", "default": "6"}, {"key": "header_colour", "label": "Header", "default": "red"}, {"key": "header_text_colour", "label": "Header text", "default": "auto"},
    ]},
    {"id": "sensor", "name": "Sensor", "description": "A value from any Home Assistant entity.", "needs_image": False, "type": "sensor", "live": True, "fields": [
        {"key": "entity_id", "label": "Entity", "default": ""}, {"key": "friendly_name", "label": "Name", "default": "Temperature"}, {"key": "value", "label": "Value", "default": "21.4"},
        {"key": "unit", "label": "Unit", "default": "°C"}, {"key": "subline", "label": "Detail", "default": "Living room"}, {"key": "alert", "label": "Red alert screen", "default": "auto"},
    ]},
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


def _pair(value: Any, default: tuple[str, str] = ("black", "white")) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """'text-background' with any of the four panel colours, for example 'yellow-yellow'."""
    parts = str(value or "").lower().split("-", 1)
    text = parts[0] if parts and parts[0] in _COLOURS else default[0]
    background = parts[1] if len(parts) == 2 and parts[1] in _COLOURS else default[1]
    return _COLOURS[text], _COLOURS[background]


@lru_cache(maxsize=256)
def _font(size: int, face: str = "sans") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = {
        "serif": ("DejaVuSerif.ttf", "/System/Library/Fonts/Supplemental/Georgia.ttf"),
        "mono": ("DejaVuSansMono.ttf", "/System/Library/Fonts/Menlo.ttc"),
        "sans": ("DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"),
    }.get(face, ("DejaVuSans.ttf",))
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _safe(value: Any, limit: int = 1000) -> str:
    text = str(value or "").replace("\t", " ")[:limit]
    return "".join(char for char in text if char.isprintable())


def _text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], value: Any, *, size: int = 20, fill=_BLACK, face: str = "sans") -> None:
    draw.text(xy, _safe(value), fill=fill, font=_font(size, face))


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


def _draw_wrapped(canvas: Image.Image, text: str, *, size: int, alignment: str = "left", face: str = "sans", fill=_BLACK,
                  box: tuple[int, int, int, int] = (18, 18, WIDTH - 18, HEIGHT - 18), max_lines: int = 10) -> None:
    draw = ImageDraw.Draw(canvas)
    font = _font(size, face)
    x0, y0, x1, y1 = box
    lines = _wrap(draw, _safe(text, 140), font, x1 - x0)[:max_lines]
    line_height = max(size + 6, 24)
    y = max(y0, (y0 + y1 - len(lines) * line_height) // 2)
    for line in lines:
        width = draw.textlength(line, font=font)
        x = x0 if alignment == "left" else x1 - width if alignment == "right" else x0 + (x1 - x0 - width) / 2
        draw.text((int(x), y), line, fill=fill, font=font)
        y += line_height


def _ellipsize(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text.rstrip() + "…", font=font) > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


def _header(draw: ImageDraw.ImageDraw, text: str, *, size: int = 22, fill=_WHITE) -> None:
    """Header text in the 56 px bar: one line down to size-4, then two smaller lines (16 px down to 13 px)."""
    _fit(draw, text, (16, 5, WIDTH - 16, 51), size=size, single_min=size - 4, wrap_size=16, min_size=13,
         fill=fill, max_lines=2, valign="middle", spacing=1.1)


def _fit(draw: ImageDraw.ImageDraw, text: Any, box: tuple[int, int, int, int], *, size: int, min_size: int,
         fill=_BLACK, face: str = "sans", max_lines: int = 1, align: str = "left", valign: str = "top",
         spacing: float = 1.18, single_min: int | None = None, wrap_size: int | None = None, measure: bool = False) -> int:
    """Draw text inside box so it always fits.

    Order: one line from size down to single_min; then, if max_lines > 1, wrapped text from wrap_size
    down to min_size (so a second line also means smaller type); "…" only as a last resort.
    Without single_min/wrap_size it shrinks and wraps together (used for free text notes).
    Returns the y coordinate below the last line; measure=True only measures."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    text = _safe(text)
    one_line = " ".join(text.split())

    def attempt(candidate: int, wrap: bool):
        font = _font(candidate, face)
        lines = _wrap(draw, text, font, width) if wrap else [one_line]
        line_height = int(candidate * spacing)
        if (len(lines) <= max_lines and candidate + line_height * (len(lines) - 1) <= height
                and all(draw.textlength(line, font=font) <= width for line in lines)):
            return font, lines, line_height, candidate
        return None

    staged = single_min is not None or wrap_size is not None
    plan = ([(c, False) for c in range(size, (single_min or size) - 1, -1)]
            + ([(c, True) for c in range(wrap_size or size, min_size - 1, -1)] if max_lines > 1 else
               [(c, False) for c in range((single_min or size) - 1, min_size - 1, -1)])) if staged else \
        [(c, max_lines > 1) for c in range(size, min_size - 1, -1)]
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
        draw.text((int(x), int(y)), line, fill=fill, font=font)
        y += line_height
    return int(y)


def create_template(template_id: str, values: dict[str, Any] | None = None, source: Image.Image | None = None) -> Image.Image:
    """Return a 400×300 RGB canvas for the requested content type."""
    if template_id not in _SPEC_BY_ID:
        raise ValueError(f"Unknown template: {template_id}")
    spec = _SPEC_BY_ID[template_id]
    values = values or {}
    if spec["needs_image"] and source is None:
        raise ValueError("This template requires an image")
    if template_id == "photo":
        return ImageOps.fit(source.convert("RGB"), (WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    if template_id == "photo_clock":
        image = ImageOps.fit(source.convert("RGB"), (WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 236, WIDTH, HEIGHT), fill=_BLACK)
        _text(draw, (22, 250), values.get("time", "12:34"), size=34, fill=_WHITE)
        return image

    canvas = Image.new("RGB", (WIDTH, HEIGHT), _WHITE)
    draw = ImageDraw.Draw(canvas)

    if template_id == "text":
        size = {"S": 30, "M": 42, "L": 58, "XL": 80}.get(str(values.get("size", "M")).upper(), 42)
        fg, bg = _pair(values.get("colour_scheme", "black-white"))
        canvas = Image.new("RGB", (WIDTH, HEIGHT), bg)
        _fit(ImageDraw.Draw(canvas), _safe(values.get("text", ""), 400), (18, 18, WIDTH - 18, HEIGHT - 18), size=size,
             min_size=14, fill=fg, face=str(values.get("typeface", "sans")), max_lines=12,
             align=str(values.get("alignment", "center")), valign="middle")
        return canvas

    if template_id in {"agenda", "weather_calendar"}:
        header_colour = _colour(values.get("header_colour"), _BLACK)
        header_text = _text_on(header_colour, values.get("header_text_colour"))
        draw.rectangle((0, 0, WIDTH, 56), fill=header_colour)
        if template_id == "weather_calendar":
            title = f"{_safe(values.get('location', 'Home'), 80)} · {_safe(values.get('temperature', '18 °C'), 12)}"
            _header(draw, title, size=21, fill=header_text)
        else:
            _header(draw, f"{datetime.now().strftime('%a · %d %b')}  {values.get('calendar', 'Agenda')}", fill=header_text)
        events = [line for line in str(values.get("events", "")).splitlines() if line.strip()]
        y = 66
        for index, event in enumerate(events[:8]):
            height = _fit(draw, event, (18, y, WIDTH - 18, HEIGHT), size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2, measure=True) - y
            if y + height > HEIGHT - 6:
                _text(draw, (18, HEIGHT - 22), f"+{len(events) - index} more", size=14, fill=(110, 110, 110))
                break
            _fit(draw, event, (18, y, WIDTH - 18, y + height), size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2)
            y += height + 6
            if index < len(events) - 1:
                draw.line((18, y - 3, WIDTH - 18, y - 3), fill=(200, 200, 200), width=1)
        return canvas

    if template_id == "weekly_menu":
        header_colour = _colour(values.get("header_colour"), _BLACK)
        draw.rectangle((0, 0, WIDTH, 56), fill=header_colour)
        _header(draw, f"WEEKLY MENU · WEEK {datetime.now().isocalendar().week}",
                fill=_text_on(header_colour, values.get("header_text_colour")))
        days = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
        meals = str(values.get("days", "")).splitlines()
        today = datetime.now().weekday()
        for index, day in enumerate(days):
            y = 58 + index * 34
            if values.get("highlight_today", "true") in (True, "true", "yes", "1") and index == today:
                draw.rectangle((0, y, WIDTH, y + 33), fill=_YELLOW)
                day_fill = _RED
            else:
                day_fill = _BLACK
            _text(draw, (16, y + 7), day, size=17, fill=day_fill)
            _fit(draw, meals[index] if index < len(meals) else "—", (92, y + 2, WIDTH - 14, y + 32), size=18, single_min=17, wrap_size=14, min_size=12,
                 max_lines=2, valign="middle", spacing=1.1)
        return canvas

    if template_id == "reminders":
        header_colour = _colour(values.get("header_colour"), _RED)
        draw.rectangle((0, 0, WIDTH, 56), fill=header_colour)
        _header(draw, str(values.get("list", "Reminders")), fill=_text_on(header_colour, values.get("header_text_colour")))
        items = [line for line in str(values.get("items", "")).splitlines() if line.strip()]
        try:
            limit = max(1, min(8, int(values.get("show_max", 6))))
        except (TypeError, ValueError):
            limit = 6
        y = 72
        for index, item in enumerate(items[:limit]):
            height = _fit(draw, item, (50, y, WIDTH - 18, HEIGHT), size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2, measure=True) - y
            if y + height > HEIGHT - 8:
                _text(draw, (50, HEIGHT - 24), f"+{len(items) - index} more", size=14, fill=(110, 110, 110))
                break
            draw.rectangle((18, y + 2, 37, y + 21), outline=_BLACK, width=2)
            _fit(draw, item, (50, y, WIDTH - 18, y + height), size=18, single_min=18, wrap_size=15, min_size=13, max_lines=2)
            y += height + 12
        if not items:
            _text(draw, (18, 90), "No open items", size=20)
        return canvas

    if template_id in {"sensor", "energy"}:
        truthy = (True, "true", "yes", "1")
        alert = values.get("alert") in truthy or (
            values.get("alert") in (None, "", "auto") and values.get("alert_active") in truthy)
        if alert:
            canvas = Image.new("RGB", (WIDTH, HEIGHT), _RED)
            draw = ImageDraw.Draw(canvas)
        fg = _WHITE if alert else _BLACK
        if template_id == "energy":
            usage = _positive_number(values.get("usage", 0), "usage")
            target = _positive_number(values.get("target", 1), "daily target")
            if target == 0:
                raise ValueError("Daily target must be greater than zero")
            progress = min(1.0, usage / target)
            _text(draw, (20, 32), values.get("date", "Today"), size=22, fill=fg)
            _text(draw, (20, 88), f"{usage:g} kWh", size=42, fill=fg)
            _text(draw, (20, 142), f"of {target:g} kWh daily target", size=18, fill=fg)
            draw.rectangle((20, 192, 380, 234), outline=fg, width=3)
            fill_width = int(352 * progress)
            if fill_width:
                draw.rectangle((24, 196, 24 + fill_width, 230), fill=_YELLOW if not alert else _WHITE)
            _text(draw, (20, 252), f"{round(progress * 100)}% of daily target", size=18, fill=fg)
            return canvas
        _fit(draw, values.get("friendly_name", "Sensor"), (20, 22, WIDTH - 20, 80), size=24, single_min=21, wrap_size=19,
             min_size=15, fill=fg, max_lines=2)
        _fit(draw, values.get("value", "—"), (20, 88, WIDTH - 20, 162), size=62, min_size=26, fill=fg)
        _fit(draw, values.get("unit", ""), (24, 172, WIDTH - 20, 206), size=28, min_size=16, fill=fg)
        _fit(draw, values.get("subline", ""), (22, 230, WIDTH - 20, 260), size=18, min_size=12, fill=fg)
        _text(draw, (22, 270), f"Updated {datetime.now().strftime('%H:%M')}", size=14, fill=fg)
        return canvas

    if template_id == "notification":
        draw.rectangle((0, 0, WIDTH, 72), fill=_RED)
        draw.ellipse((18, 18, 54, 54), fill=_WHITE)
        _text(draw, (30, 21), "!", size=25, fill=_RED)
        _text(draw, (68, 23), "NOTIFICATION", size=22, fill=_WHITE)
        _fit(draw, values.get("title", "Notification"), (18, 88, 382, 204), size=34, min_size=16, max_lines=4)
        _fit(draw, values.get("subtitle", values.get("message", "")), (18, 214, 382, 262), size=18, min_size=12, max_lines=2)
        _text(draw, (18, 270), datetime.now().strftime("%H:%M"), size=16, fill=_RED)
        return canvas

    raise ValueError(f"Template not implemented yet: {template_id}")


def _positive_number(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{label.capitalize()} must be a number") from err
    if not isfinite(number) or number < 0:
        raise ValueError(f"{label.capitalize()} must be a finite, non-negative number")
    return number
