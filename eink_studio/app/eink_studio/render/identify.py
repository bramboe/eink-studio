"""The identify image: which frame is which, and proof that all four panel colours work.

A large digit (1, 2, 3… one per frame found), the case colour name, and a strip of the four panel
colours along the bottom (product decision for stock firmware, see the screens handover §5)."""

from __future__ import annotations

from PIL import Image, ImageDraw

from .templates import _font

COLOUR_NAMES = {"black": "Black", "white": "White", "blue": "Blue", "red": "Red"}
_STRIP = ((0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0))


def identify_image(number: int, colour: str | None = None) -> Image.Image:
    img = Image.new("RGB", (400, 300), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    digit = str(max(1, min(int(number), 99)))
    font = _font(168, None, True)
    box = draw.textbbox((0, 0), digit, font=font)
    draw.text(((400 - (box[2] - box[0])) / 2 - box[0], 22 - box[1]), digit, font=font, fill=(0, 0, 0))
    label = COLOUR_NAMES.get(colour or "", "PicPak")
    small = _font(44, None, True)
    box = draw.textbbox((0, 0), label, font=small)
    draw.text(((400 - (box[2] - box[0])) / 2 - box[0], 198 - box[1]), label, font=small, fill=(0, 0, 0))
    for i, colour_rgb in enumerate(_STRIP):
        draw.rectangle((i * 100, 254, i * 100 + 99, 299), fill=colour_rgb)
    draw.rectangle((100, 254, 199, 299), outline=(0, 0, 0), width=2)  # keep the white block visible
    return img
