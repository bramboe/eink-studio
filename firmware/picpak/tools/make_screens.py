"""Draw the firmware's own screens with the app's fonts and logo.

    python firmware/picpak/tools/make_screens.py [--preview DIR]

Writes main/assets/*.bin (400x300, 2 bits per pixel, bottom row first) and main/screen_glyphs.h, the characters
the frame fills in itself: the setup code and the end of its name.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parents[1] / "eink_studio" / "app"))
from eink_studio.render import render_flat  # noqa: E402
from eink_studio.render.templates import _load_font  # noqa: E402

BLACK, WHITE, YELLOW, RED = (0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)
CODE_BOX = (24, 106, 376, 178)  # keep in step with CODE_* in screens.c
NAME_AT = (24, 262)  # keep in step with NAME_* in screens.c
CODE_SIZE, NAME_SIZE = 64, 18
VALUES_AT = (130, 116, 142)  # left, battery, firmware; keep in step with screens.c


def font(size: int, bold: bool = False):
    return _load_font(size, "sans", bold)


def text_mask(text: str, size: int, bold: bool) -> Image.Image:
    """Crisp letters without greys: drawn four times as large, so dots and thin strokes survive the step down."""
    face = font(size * 4, bold)
    stroke = 1 + size // 12 if getattr(face, "faux_bold", False) else 0
    ascent, descent = face.getmetrics()
    height = ascent + descent + (-(ascent + descent)) % 4
    width = round(face.getlength(text)) + 2 * stroke
    big = Image.new("L", (width + (-width) % 4, height), 0)
    ImageDraw.Draw(big).text((stroke, 0), text, font=face, fill=255, stroke_width=stroke)
    return big.resize((big.width // 4, big.height // 4), Image.BOX).point(lambda v: 255 if v >= 112 else 0)


def write(draw, x: int, baseline: int, text: str, size: int, bold: bool = False) -> int:
    mask = text_mask(text, size, bold)
    ascent = font(size * 4, bold).getmetrics()[0] // 4
    draw.bitmap((x, baseline - ascent), mask, fill=BLACK)
    return mask.width


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (400, 300), WHITE)
    draw = ImageDraw.Draw(img)
    # The logo: the four colours of the panel in one square.
    for x, y, colour in ((24, 24, BLACK), (35, 24, WHITE), (24, 35, RED), (35, 35, YELLOW)):
        draw.rectangle((x, y, x + 10, y + 10), fill=colour)
    draw.rectangle((23, 23, 46, 46), outline=BLACK)
    write(draw, 56, 41, "E-Ink Studio", 18, True)
    return img, draw


def lines(draw, y: int, rows: list[str], size: int = 17, step: int = 24, bold: bool = False) -> None:
    for i, row in enumerate(rows):
        assert write(draw, 24, y + i * step, row, size, bold) <= 356, row


def setup() -> Image.Image:
    img, draw = canvas()
    lines(draw, 88, ["Enter this code in the app"], 22, bold=True)
    draw.rectangle(CODE_BOX, outline=BLACK, width=2)
    lines(
        draw,
        208,
        ["In E-Ink Studio, open Add screen and", "choose this frame. Not listed? Press its button."],
        16,
        22,
    )
    return img


def accepted() -> Image.Image:
    img, draw = canvas()
    # A tick, so it is clear from a distance that something changed.
    draw.line(((26, 80), (34, 88), (50, 68)), fill=RED, width=5)
    write(draw, 60, 88, "Code accepted", 22, True)
    draw.rectangle(CODE_BOX, outline=BLACK, width=2)
    lines(draw, 208, ["Next: Wi-Fi. In the app, choose your network", "and enter its password."], 16, 22)
    return img


def ready() -> Image.Image:
    img, draw = canvas()
    lines(draw, 108, ["Connected to Wi-Fi"], 30, bold=True)
    lines(draw, 150, ["In E-Ink Studio, open Add screen and add", "this frame. Then press its button."])
    return img


def battery() -> Image.Image:
    img, draw = canvas()
    draw.rounded_rectangle((24, 78, 124, 126), 6, outline=BLACK, width=4)
    draw.rectangle((125, 92, 132, 112), fill=BLACK)
    draw.rectangle((32, 86, 44, 118), fill=RED)
    lines(draw, 172, ["Battery empty"], 30, bold=True)
    lines(
        draw,
        208,
        ["Charge this frame. Your content comes back", "by itself, or press the button after charging."],
        16,
    )
    return img


def charge(title: str, fill: int, colour, labels: tuple[str, str], rows: list[str]) -> Image.Image:
    img, draw = canvas()
    # The battery of the empty screen, now at the right, so the two values stay where they are on the computer screen.
    draw.rounded_rectangle((268, 74, 364, 122), 6, outline=BLACK, width=4)
    draw.rectangle((365, 88, 372, 108), fill=BLACK)
    draw.rectangle((276, 82, 276 + fill, 114), fill=colour)
    lines(draw, 92, [title], 26, bold=True)
    ascent = font(NAME_SIZE * 4, True).getmetrics()[0] // 4
    for label, top in zip(labels, VALUES_AT[1:]):
        assert write(draw, 24, top + ascent, label, NAME_SIZE) <= VALUES_AT[0] - 30, label
    lines(draw, 188, rows, 16, 22)
    return img


def charging() -> Image.Image:
    img = charge(
        "Charging",
        40,
        YELLOW,
        ("Started at", "Firmware"),
        [
            "This screen tells you when it is full.",
            "Your image comes back when you unplug,",
            "or press the button.",
        ],
    )
    # A bolt over the battery: charging, also from a distance.
    ImageDraw.Draw(img).polygon(
        ((322, 78), (302, 101), (315, 101), (310, 118), (331, 94), (318, 94)), fill=BLACK, outline=WHITE
    )
    return img


def charged() -> Image.Image:
    img = charge(
        "Fully charged",
        80,
        BLACK,
        ("Took about", "Firmware"),
        [
            "You can unplug this frame.",
            "Your image comes back when you do,",
            "press the button, or after an hour.",
        ],
    )
    ImageDraw.Draw(img).line(((300, 98), (312, 110), (334, 86)), fill=WHITE, width=5)
    return img


def computer() -> Image.Image:
    img, draw = canvas()
    lines(draw, 92, ["Connected to a computer"], 26, bold=True)
    ascent = font(NAME_SIZE * 4, True).getmetrics()[0] // 4
    for label, top in zip(("Battery", "Firmware"), VALUES_AT[1:]):
        assert write(draw, 24, top + ascent, label, NAME_SIZE) <= VALUES_AT[0] - 30
    lines(
        draw,
        188,
        ["Your image comes back when you unplug,", "press the button, or after 5 minutes."],
        16,
        22,
    )
    lines(draw, 238, ["Other Wi-Fi? Hold the button for 10 seconds."], 16)
    return img


def glyphs(chars: str, size: int, bold: bool) -> list[tuple[str, int, int, bytes]]:
    rows = []
    for ch in chars:
        img = text_mask(ch, size, bold).convert("1")
        data = img.tobytes()
        assert len(data) == (img.width + 7) // 8 * img.height
        rows.append((ch, img.width, img.height, data))
    return rows


def c_font(name: str, rows) -> str:
    out = []
    for i, (_, _, _, data) in enumerate(rows):
        body = ",".join(str(b) for b in data)
        out.append(f"static const uint8_t {name}_{i}[] = {{{body}}};")
    table = ", ".join(f"{{'{ch}', {w}, {h}, {name}_{i}}}" for i, (ch, w, h, _) in enumerate(rows))
    out.append(f"static const screen_glyph_t {name}[] = {{{table}}};")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()
    assets = HERE / "main" / "assets"
    assets.mkdir(exist_ok=True)
    for name, draw in {
        "setup": setup,
        "accepted": accepted,
        "ready": ready,
        "battery": battery,
        "computer": computer,
        "charging": charging,
        "charged": charged,
    }.items():
        img = draw()
        (assets / f"screen_{name}.bin").write_bytes(render_flat(img.tobytes()).frame)
        if args.preview:
            args.preview.mkdir(parents=True, exist_ok=True)
            img.save(args.preview / f"{name}.png")
    header = (
        "// Generated by tools/make_screens.py. Do not edit.\n"
        "// SPDX-License-Identifier: AGPL-3.0-or-later\n#pragma once\n#include <stdint.h>\n"
        "typedef struct { char ch; uint8_t width, height; const uint8_t *bits; } screen_glyph_t;\n"
        + c_font("code_font", glyphs("0123456789", CODE_SIZE, True))
        + "\n"
        + c_font("name_font", glyphs("PicPak 0123456789ABCDEF:.%hmn", NAME_SIZE, True))
        + "\n"
    )
    (HERE / "main" / "screen_glyphs.h").write_text(header, encoding="ascii")


if __name__ == "__main__":
    main()
