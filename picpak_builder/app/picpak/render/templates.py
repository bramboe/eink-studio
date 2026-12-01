"""Built-in layouts rendered to the PicPak's four logical BWRY colours."""

from __future__ import annotations

from datetime import datetime
from math import isfinite
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import HEIGHT, WIDTH

TEMPLATE_SPECS = (
    {
        "id": "photo",
        "name": "Photo",
        "description": "Photo fitted to the panel.",
        "needs_image": True,
        "fields": [],
    },
    {
        "id": "photo_clock",
        "name": "Photo + clock",
        "description": "Photo with a contrasting clock bar.",
        "needs_image": True,
        "fields": [{"key": "time", "label": "Time", "default": "12:34"}],
    },
    {
        "id": "weather_calendar",
        "name": "Weather + calendar",
        "description": "Weather card with upcoming events.",
        "needs_image": False,
        "fields": [
            {"key": "location", "label": "Location", "default": "Home"},
            {"key": "temperature", "label": "Temperature", "default": "18 °C"},
            {"key": "condition", "label": "Weather", "default": "Cloudy"},
            {"key": "events", "label": "Events (one per line)", "default": "09:00  Coffee\n13:30  Walk", "multiline": True},
        ],
    },
    {
        "id": "notification",
        "name": "Notification",
        "description": "Clear notification with a title and message.",
        "needs_image": False,
        "fields": [
            {"key": "title", "label": "Title", "default": "New notification"},
            {"key": "message", "label": "Message", "default": "The front door is open."},
        ],
    },
    {
        "id": "energy",
        "name": "Energy",
        "description": "Daily energy use with a target and progress bar.",
        "needs_image": False,
        "fields": [
            {"key": "usage", "label": "Usage (kWh)", "default": "6.4"},
            {"key": "target", "label": "Daily target (kWh)", "default": "10"},
            {"key": "date", "label": "Date label", "default": "Today"},
        ],
    },
)

_SPEC_BY_ID = {spec["id"]: spec for spec in TEMPLATE_SPECS}
_BLACK = (0, 0, 0)
_WHITE = (255, 255, 255)
_YELLOW = (255, 255, 0)
_RED = (255, 0, 0)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def _text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], value: Any, *, size: int = 20, fill=_BLACK) -> None:
    """Draw clipped, printable user text using Pillow's bundled bitmap font."""
    safe = str(value or "").replace("\t", " ")
    safe = "".join(char for char in safe if char.isprintable())
    draw.text(xy, safe, fill=fill, font=_font(size))


def create_template(
    template_id: str,
    values: dict[str, Any] | None = None,
    source: Image.Image | None = None,
) -> Image.Image:
    """Return an RGB canvas for a built-in layout; the normal renderer packs it."""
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

    if template_id == "weather_calendar":
        draw.rectangle((0, 0, WIDTH, 58), fill=_BLACK)
        _text(draw, (18, 14), values.get("location", "Home"), size=24, fill=_WHITE)
        draw.rectangle((0, 60, 190, 202), fill=_YELLOW)
        _text(draw, (18, 82), values.get("temperature", "18 °C"), size=34)
        _text(draw, (18, 140), values.get("condition", "Cloudy"), size=16)
        _text(draw, (214, 80), "AGENDA", size=18, fill=_RED)
        events = str(values.get("events", "")).splitlines()[:4]
        for index, event in enumerate(events):
            y = 112 + index * 32
            draw.line((210, y - 5, 390, y - 5), fill=_BLACK, width=2)
            _text(draw, (216, y), event[:27], size=15)
        draw.rectangle((0, 218, WIDTH, HEIGHT), fill=_BLACK)
        _text(draw, (18, 254), datetime.now().strftime("%A  %d-%m"), size=20, fill=_WHITE)
        return canvas

    if template_id == "notification":
        draw.rectangle((0, 0, WIDTH, 66), fill=_RED)
        _text(draw, (20, 18), values.get("title", "New notification"), size=25, fill=_WHITE)
        draw.rectangle((0, 68, WIDTH, 74), fill=_BLACK)
        message = str(values.get("message", ""))
        words = message.split()
        lines: list[str] = []
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if len(candidate) > 34 and line:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        for index, text in enumerate(lines[:6]):
            _text(draw, (22, 104 + index * 29), text, size=20)
        draw.rectangle((0, 274, WIDTH, HEIGHT), fill=_YELLOW)
        _text(draw, (20, 278), "PICPAK BUILDER", size=13)
        return canvas

    if template_id == "energy":
        usage = _positive_number(values.get("usage", 0), "usage")
        target = _positive_number(values.get("target", 1), "daily target")
        if target == 0:
            raise ValueError("Daily target must be greater than zero")
        progress = min(1.0, usage / target) if target else 0
        draw.rectangle((0, 0, WIDTH, 60), fill=_BLACK)
        _text(draw, (18, 15), values.get("date", "Today"), size=24, fill=_WHITE)
        _text(draw, (20, 86), f"{usage:g} kWh", size=33)
        _text(draw, (20, 130), f"of {target:g} kWh daily target", size=18)
        draw.rectangle((20, 180, 380, 228), outline=_BLACK, width=4)
        fill_width = int(352 * progress)
        if fill_width:
            draw.rectangle((24, 184, 24 + fill_width, 224), fill=_RED if progress >= 1 else _YELLOW)
        _text(draw, (20, 248), f"{round(progress * 100)}% of daily target", size=18)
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
