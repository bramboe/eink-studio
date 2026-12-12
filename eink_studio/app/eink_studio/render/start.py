"""The picture on a screen without content: a QR code that opens that screen in the app."""

from __future__ import annotations

import segno
from PIL import Image

from . import HEIGHT, WIDTH
from .templates import _BLACK, _DIMS, _RES, _WHITE, _draw, _fit, _new


def start_image(name: str, link: str, *, resolution: int = 1, portrait: bool = False) -> Image.Image:
    """Laid out at 400×300 (or 300×400), times `resolution`."""
    resolution = max(1, int(resolution))
    res = _RES.set(resolution)
    dims = _DIMS.set((HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT))
    try:
        width, height = _DIMS.get()
        canvas = _new(_WHITE)
        draw = _draw(canvas)
        code = [list(row) for row in segno.make(link, error="m").matrix]
        # Whole pixels per module, or the code gets hard to scan. The white around it is its quiet zone.
        room = width - 60 if portrait else 208
        module = max(1, room // len(code))
        side = module * len(code)
        left = (width - side) // 2 if portrait else 24 + (208 - side) // 2
        top = 28 if portrait else (height - side) // 2
        for y, row in enumerate(code):
            for x, dark in enumerate(row):
                if dark:
                    x0, y0 = left + x * module, top + y * module
                    draw.rectangle(
                        (x0, y0, x0 + module - 1 / resolution, y0 + module - 1 / resolution), fill=_BLACK
                    )
        if portrait:
            under = top + side
            _fit(draw, name, (16, under + 20, width - 16, under + 48), size=24, min_size=14, align="center")
            _fit(
                draw,
                "Scan to choose what this screen shows",
                (16, under + 54, width - 16, height - 10),
                size=17,
                min_size=13,
                max_lines=3,
                align="center",
            )
        else:
            _fit(draw, name, (250, 60, 388, 132), size=24, min_size=14, max_lines=3, valign="bottom")
            _fit(
                draw,
                "Scan to choose what this screen shows",
                (250, 146, 388, 250),
                size=17,
                min_size=13,
                max_lines=5,
            )
        return canvas
    finally:
        _DIMS.reset(dims)
        _RES.reset(res)
