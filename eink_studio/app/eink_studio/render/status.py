"""The status page of a frame (status_screen.py): its name, a list of what the app knows, and what happens next."""

from __future__ import annotations

from PIL import Image

from . import HEIGHT, WIDTH
from .templates import _BLACK, _DIMS, _WHITE, _draw, _fit, _new

_ROW = 25


def status_image(
    name: str, rows: list[tuple[str, str]], footer: str, *, portrait: bool = False
) -> Image.Image:
    """Laid out at 400×300, or 300×400."""
    dims = _DIMS.set((HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT))
    try:
        width, height = _DIMS.get()
        canvas = _new(_WHITE)
        draw = _draw(canvas)
        _fit(draw, name, (20, 14, width - 20, 44), size=26, min_size=15)
        draw.rectangle((20, 50, width - 21, 51), fill=_BLACK)
        value_at = 118 if portrait else 146
        bottom = height - 34
        top = 62
        for label, value in rows[: (bottom - top) // _ROW]:
            _fit(draw, label, (20, top, value_at - 8, top + _ROW - 4), size=16, min_size=11)
            _fit(draw, value, (value_at, top, width - 20, top + _ROW - 4), size=16, min_size=12)
            top += _ROW
        _fit(draw, footer, (20, bottom + 4, width - 20, height - 8), size=15, min_size=11)
        return canvas
    finally:
        _DIMS.reset(dims)
