"""What a frame shows while new firmware goes to it over Bluetooth.

The original program shows it, so it cannot count along: how far it is stays in the app."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .templates import _font

_BLACK, _WHITE, _YELLOW, _RED = (0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)
_LINES = (
    "This takes 10 to 30 minutes.",
    "Keep the frame near the Bluetooth proxy",
    "and leave its button alone.",
)
_FOOT = ("Follow the progress in E-Ink Studio.", "Still here after an hour? Start again there.")


def installing_image() -> Image.Image:
    img = Image.new("RGB", (400, 300), _WHITE)
    draw = ImageDraw.Draw(img)

    def centred(text: str, y: int, size: int, bold: bool = False, fill=_BLACK) -> None:
        font = _font(size, None, bold)
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(((400 - box[2] + box[0]) / 2 - box[0], y), text, font=font, fill=fill)

    # The logo and name, as on the firmware's own screens: the four colours of the panel in one square.
    name, font = "E-Ink Studio", _font(26, None, True)
    box = draw.textbbox((0, 0), name, font=font)
    left = round((400 - (44 + 14 + box[2] - box[0])) / 2)
    for x, y, colour in ((0, 0, _BLACK), (21, 0, _WHITE), (0, 21, _RED), (21, 21, _YELLOW)):
        draw.rectangle((left + 1 + x, 29 + y, left + 21 + x, 49 + y), fill=colour)
    draw.rectangle((left, 28, left + 43, 71), outline=_BLACK, width=1)
    draw.text((left + 58 - box[0], 50 - (box[1] + box[3]) / 2), name, font=font, fill=_BLACK)

    centred("Installing firmware", 92, 34, True)
    for i, line in enumerate(_LINES):
        centred(line, 146 + i * 24, 18)
    draw.rectangle((0, 236, 399, 299), fill=_BLACK)
    centred(_FOOT[0], 243, 18, True, _WHITE)
    centred(_FOOT[1], 268, 16, False, _WHITE)
    return img
