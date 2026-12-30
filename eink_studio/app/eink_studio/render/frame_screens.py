"""The screens a frame draws by itself: during the setup, on a computer or a charger, and with an empty battery.

The firmware has them prepared (firmware/picpak/tools/make_screens.py) and fills in the code, the values and its name.
The app draws the same ones here, to show what is on a panel without the frame having to send a picture.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from . import RenderResult, render_flat
from .templates import _load_font

BLACK, WHITE, YELLOW, RED = (0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)
CODE_BOX = (24, 106, 376, 178)  # keep in step with CODE_* in the firmware's screen_compose.c
NAME_AT = (24, 262)  # and with NAME_*
VALUES_AT = (130, 116, 142)  # left, the value, the version: VALUE_* and VERSION_Y
CODE_SIZE, NAME_SIZE = 64, 18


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


# By the name the firmware reports them with: screen_name() in its screens.h.
SCREENS = {
    "setup": setup,
    "accepted": accepted,
    "ready": ready,
    "battery": battery,
    "computer": computer,
    "charging": charging,
    "charged": charged,
}
WITH_VALUES = ("computer", "charging", "charged")


def _fill(img: Image.Image, x: int, top: int, text: str) -> None:
    """Letter by letter, as the frame does it."""
    draw = ImageDraw.Draw(img)
    for char in text:
        mask = text_mask(char, NAME_SIZE, True)
        draw.bitmap((x, top), mask, fill=BLACK)
        x += mask.width


def own_screen(which: str, name: str = "", value: str = "", version: str = "") -> RenderResult:
    """One of them as it is on the panel of the frame with this name. The code of the setup is left out."""
    img = SCREENS[which]()
    _fill(img, *NAME_AT, name)
    if which in WITH_VALUES:
        _fill(img, VALUES_AT[0], VALUES_AT[1], value)
        _fill(img, VALUES_AT[0], VALUES_AT[2], version)
    return render_flat(img.tobytes())
