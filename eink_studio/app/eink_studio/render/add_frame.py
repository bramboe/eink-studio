"""The question on a frame whose button can add a new one (add_by_button.py)."""

from __future__ import annotations

from PIL import Image

from . import HEIGHT, WIDTH
from .templates import _BLACK, _DIMS, _WHITE, _draw, _fit, _font, _new, _put


def add_frame_image(
    name: str, minutes: int, *, twice: bool = False, more: bool = False, portrait: bool = False
) -> Image.Image:
    """Laid out at 400×300, or 300×400. `name` is what the new frame has on its own screen.

    `twice`: pressing twice is a quick no. `more`: there is another new frame, which gets its own question."""
    dims = _DIMS.set((HEIGHT, WIDTH) if portrait else (WIDTH, HEIGHT))
    try:
        width, height = _DIMS.get()
        left, right = 20, width - 20
        canvas = _new(_WHITE)
        draw = _draw(canvas)
        _fit(draw, "Add this new frame?", (left, 16, right, 50), size=28, min_size=20)
        draw.rectangle((left, 60, right - 1, 118), outline=_BLACK, width=2)
        _fit(
            draw,
            name,
            (left + 10, 62, right - 10, 116),
            size=34,
            min_size=20,
            align="center",
            valign="middle",
        )
        under = "You see this name on its screen too."
        top = _fit(draw, under, (left, 126, right, 148), size=15, min_size=12) + 16
        no = "Press twice, or wait" if twice else "Do nothing for"
        answers = ("Press the button once more.", f"{no} about {minutes} minutes. Your image comes back.")
        for word, text in zip(("Yes", "No"), answers, strict=True):
            _put(draw, (left, top), word, _font(19, bold=True), _BLACK)
            box = (left + 48, top, right, top + (76 if portrait else 46))
            top = (
                _fit(draw, text, box, size=19, min_size=15, max_lines=3 if portrait else 2, spacing=1.2) + 10
            )
        if more:
            text = "There is another new frame. It gets a question of its own after this one."
            _fit(draw, text, (left, height - 42, right, height - 8), size=14, min_size=11, max_lines=2)
        return canvas
    finally:
        _DIMS.reset(dims)
