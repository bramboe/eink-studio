"""The small red battery in the top right corner of an image, as the frame hangs (low_battery.py)."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from . import FRAME_BYTES, HEIGHT, PANEL_COLORS, WIDTH, pack, unpack
from . import shades as shade

_WHITE, _RED = 1, 3  # colour codes of the panel
PLATE = (38, 24)
MARGIN = 8  # from the edge, so the border of the child lock fits beside it


def _draw(image: Image.Image, white, red) -> None:
    draw = ImageDraw.Draw(image)
    left, top = image.width - MARGIN - PLATE[0], MARGIN
    # The white plate keeps it readable on a dark image, and on a red one.
    draw.rounded_rectangle((left, top, left + PLATE[0] - 1, top + PLATE[1] - 1), 5, fill=white)
    draw.rounded_rectangle((left + 4, top + 5, left + 30, top + 18), 2, outline=red, width=2)
    draw.rectangle((left + 31, top + 9, left + 33, top + 14), fill=red)
    draw.rectangle((left + 8, top + 9, left + 11, top + 14), fill=red)


def with_battery(frame: bytes, portrait: bool = False) -> bytes:
    """The same image for the panel, in four colours or in 16 shades, with the icon on it."""
    if len(frame) == FRAME_BYTES:
        image = Image.frombytes("L", (WIDTH, HEIGHT), bytes(unpack(frame)))
        return pack(_upright(image, portrait, _WHITE, _RED).tobytes())
    image = Image.fromarray(shade.unpack_shades(frame).copy())
    return shade.pack_shades(np.asarray(_upright(image, portrait, shade.WHITE, shade.RED)))


def _upright(image: Image.Image, portrait: bool, white: int, red: int) -> Image.Image:
    if portrait:
        image = image.rotate(-90, expand=True)
    _draw(image, white, red)
    return image.rotate(90, expand=True) if portrait else image


def on_preview(png: bytes) -> bytes:
    """The same for the picture of a screen in the app, which is upright already."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    _draw(image, PANEL_COLORS[_WHITE], PANEL_COLORS[_RED])
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()
