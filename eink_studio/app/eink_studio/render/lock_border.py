"""The thin yellow border on a screen whose button is locked (child_lock.py).

A black line inside it keeps the yellow apart from a light image. Together they are four dots wide, 0.8 mm on a PicPak,
which is exactly one byte of its image. The border is the same on every side, so it does not matter how a frame hangs.
"""

from __future__ import annotations

import io

from PIL import Image, ImageDraw

from . import FRAME_BYTES, HEIGHT, PANEL_COLORS, WIDTH
from . import shades as shade

YELLOW_DOTS, BLACK_DOTS = 3, 1
_ROW = WIDTH // 4  # bytes
_YELLOW, _LEFT, _RIGHT = (
    b"\xaa",
    b"\xa8",
    b"\x2a",
)  # four dots each: yellow; yellow and the line; the line and yellow


def with_border(frame: bytes) -> bytes:
    """The same image for the panel, in four colours or in 16 shades, with the border over its edge."""
    if len(frame) != FRAME_BYTES:
        return _in_shades(frame)
    out = bytearray(frame)
    out[0::_ROW], out[_ROW - 1 :: _ROW] = _LEFT * HEIGHT, _RIGHT * HEIGHT
    full, line = _YELLOW * (_ROW * YELLOW_DOTS), _LEFT + bytes(_ROW - 2) + _RIGHT
    out[: len(full) + _ROW] = full + line
    out[-len(full) - _ROW :] = line + full
    return bytes(out)


def _in_shades(frame: bytes) -> bytes:
    dots, wide = shade.unpack_shades(frame).copy(), YELLOW_DOTS + BLACK_DOTS
    inside = dots[wide:-wide, wide:-wide].copy()
    dots[:] = shade.YELLOW
    dots[YELLOW_DOTS:-YELLOW_DOTS, YELLOW_DOTS:-YELLOW_DOTS] = shade.BLACK
    dots[wide:-wide, wide:-wide] = inside
    return shade.pack_shades(dots)


def on_preview(png: bytes) -> bytes:
    """The same for the picture of a screen in the app."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    draw = ImageDraw.Draw(image)
    for at in range(YELLOW_DOTS + BLACK_DOTS):
        ink = PANEL_COLORS[2 if at < YELLOW_DOTS else 0]
        draw.rectangle((at, at, image.width - 1 - at, image.height - 1 - at), outline=ink)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


assert _ROW * 4 == WIDTH and YELLOW_DOTS + BLACK_DOTS == 4
