"""Built-in PicPak content layouts, drawn in the panel's four logical colours."""

from __future__ import annotations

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
        {"key": "size", "label": "Size", "default": "M"}, {"key": "alignment", "label": "Alignment", "default": "center"}, {"key": "colour_scheme", "label": "Colour scheme", "default": "black-white"},
    ]},
    {"id": "agenda", "name": "Agenda", "description": "Events from a Home Assistant calendar or ICS feed.", "needs_image": False, "type": "agenda", "live": True, "fields": [
        {"key": "calendar", "label": "Calendar title", "default": "Agenda"}, {"key": "calendar_entity_id", "label": "Calendar entity ID", "default": ""}, {"key": "show", "label": "Show", "default": "today"}, {"key": "header_colour", "label": "Header colour", "default": "black"},
        {"key": "events", "label": "Events", "default": "09:00  Coffee\n13:30  Walk", "multiline": True},
    ]},
    {"id": "weekly_menu", "name": "Weekly menu", "description": "A week of meals from a todo list, calendar, or manual entry.", "needs_image": False, "type": "weekly_menu", "live": True, "fields": [
        {"key": "source", "label": "Source", "default": "manual"}, {"key": "todo_entity_id", "label": "To-do entity ID", "default": ""}, {"key": "calendar_entity_id", "label": "Calendar entity ID", "default": ""}, {"key": "highlight_today", "label": "Highlight today", "default": "true"}, {"key": "days", "label": "Monday to Sunday", "default": "Pasta\nSoup\nTacos\nCurry\nSalad\nPizza\nLeftovers", "multiline": True},
    ]},
    {"id": "reminders", "name": "Reminders", "description": "Open items from a Home Assistant todo list.", "needs_image": False, "type": "reminders", "live": True, "fields": [
        {"key": "list", "label": "List", "default": "Shopping list"}, {"key": "todo_entity_id", "label": "To-do entity ID", "default": ""}, {"key": "items", "label": "Items", "default": "Milk\nBread\nApples", "multiline": True}, {"key": "show_max", "label": "Show items", "default": "6"},
    ]},
    {"id": "sensor", "name": "Sensor", "description": "A value from any Home Assistant entity.", "needs_image": False, "type": "sensor", "live": True, "fields": [
        {"key": "entity_id", "label": "Entity", "default": ""}, {"key": "friendly_name", "label": "Name", "default": "Temperature"}, {"key": "value", "label": "Value", "default": "21.4"},
        {"key": "unit", "label": "Unit", "default": "°C"}, {"key": "subline", "label": "Detail", "default": "Living room"}, {"key": "alert", "label": "Red alert screen", "default": "auto"},
    ]},
)

_SPEC_BY_ID = {spec["id"]: spec for spec in TEMPLATE_SPECS}
_BLACK, _WHITE, _YELLOW, _RED = (0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)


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
        schemes = {"black-white": (_BLACK, _WHITE), "red-white": (_RED, _WHITE), "white-black": (_WHITE, _BLACK),
                   "white-red": (_WHITE, _RED), "black-yellow": (_BLACK, _YELLOW), "yellow-black": (_YELLOW, _BLACK)}
        fg, bg = schemes.get(str(values.get("colour_scheme", "black-white")), (_BLACK, _WHITE))
        canvas = Image.new("RGB", (WIDTH, HEIGHT), bg)
        _draw_wrapped(canvas, _safe(values.get("text", ""), 140), size=size, alignment=str(values.get("alignment", "center")),
                      face=str(values.get("typeface", "sans")), fill=fg)
        return canvas

    if template_id in {"agenda", "weather_calendar"}:
        header_colour = _RED if values.get("header_colour") == "red" else _BLACK
        draw.rectangle((0, 0, WIDTH, 56), fill=header_colour)
        if template_id == "weather_calendar":
            title = f"{_safe(values.get('location', 'Home'), 24)} · {_safe(values.get('temperature', '18 °C'), 12)}"
            _text(draw, (16, 13), title, size=21, fill=_WHITE)
            events = str(values.get("events", "")).splitlines()
        else:
            title = str(values.get("calendar", "Agenda"))[:24]
            _text(draw, (16, 13), f"{datetime.now().strftime('%a · %d %b')}  {title}", size=22, fill=_WHITE)
            events = str(values.get("events", "")).splitlines()
        for index, event in enumerate(events[:8]):
            y = 70 + index * 27
            if y + 24 > HEIGHT:
                break
            _text(draw, (18, y), event[:48], size=18)
            if index < len(events) - 1:
                draw.line((18, y + 23, WIDTH - 18, y + 23), fill=(200, 200, 200), width=1)
        return canvas

    if template_id == "weekly_menu":
        draw.rectangle((0, 0, WIDTH, 56), fill=_BLACK)
        _text(draw, (16, 13), f"WEEKLY MENU · WEEK {datetime.now().isocalendar().week}", size=22, fill=_WHITE)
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
            _text(draw, (92, y + 6), meals[index][:34] if index < len(meals) else "—", size=18)
        return canvas

    if template_id == "reminders":
        draw.rectangle((0, 0, WIDTH, 56), fill=_RED)
        _text(draw, (16, 13), str(values.get("list", "Reminders"))[:36], size=22, fill=_WHITE)
        items = str(values.get("items", "")).splitlines()
        try:
            limit = max(1, min(6, int(values.get("show_max", 6))))
        except (TypeError, ValueError):
            limit = 6
        for index, item in enumerate(items[:limit]):
            y = 76 + index * 34
            draw.rectangle((18, y + 3, 37, y + 22), outline=_BLACK, width=2)
            _text(draw, (50, y), item[:38], size=18)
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
        _text(draw, (20, 32), values.get("friendly_name", "Sensor"), size=22, fill=fg)
        _text(draw, (20, 88), values.get("value", "—"), size=62, fill=fg)
        _text(draw, (24, 174), values.get("unit", ""), size=28, fill=fg)
        _text(draw, (22, 234), values.get("subline", ""), size=18, fill=fg)
        _text(draw, (22, 270), f"Updated {datetime.now().strftime('%H:%M')}", size=14, fill=fg)
        return canvas

    if template_id == "notification":
        draw.rectangle((0, 0, WIDTH, 72), fill=_RED)
        draw.ellipse((18, 18, 54, 54), fill=_WHITE)
        _text(draw, (30, 21), "!", size=25, fill=_RED)
        _text(draw, (68, 23), "NOTIFICATION", size=22, fill=_WHITE)
        _draw_wrapped(canvas, _safe(values.get("title", "Notification"), 100), size=34, alignment="left", box=(18, 88, 382, 202), max_lines=3)
        _text(draw, (18, 218), values.get("subtitle", values.get("message", "")), size=18)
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
