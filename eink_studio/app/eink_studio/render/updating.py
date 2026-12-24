"""The small label on a frame's own image while new firmware goes to it over Wi-Fi."""

from __future__ import annotations

from PIL import Image, ImageDraw

from . import HEIGHT, WIDTH, pack, unpack
from .templates import _font

_BLACK, _WHITE = 0, 1  # colour codes of the panel
_TEXT = "Updating…"


def with_updating_label(frame: bytes, portrait: bool = False) -> bytes:
    """The same frame with the label in the bottom right corner, as the frame hangs."""
    image = Image.frombytes("L", (WIDTH, HEIGHT), bytes(unpack(frame)))
    if portrait:
        image = image.rotate(-90, expand=True)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # no grey edges: these are colour codes, not shades
    font = _font(16, None, True)
    box = draw.textbbox((0, 0), _TEXT, font=font)
    width, height = int(box[2] - box[0]) + 20, 28
    left, top = image.width - width - 8, image.height - height - 8
    # The white edge keeps it readable on a dark image.
    draw.rounded_rectangle((left - 2, top - 2, left + width + 1, top + height + 1), 10, fill=_WHITE)
    draw.rounded_rectangle((left, top, left + width - 1, top + height - 1), 8, fill=_BLACK)
    draw.text((left + 10 - box[0], top + (height - box[1] - box[3]) / 2), _TEXT, font=font, fill=_WHITE)
    if portrait:
        image = image.rotate(90, expand=True)
    return pack(image.tobytes())
