"""One drawing for each kind of dish, in the panel's own four colours, and the words that lead to it."""

from __future__ import annotations

import re
from math import cos, pi, sin

_BLACK, _WHITE, _YELLOW, _RED = (0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)

# The words of a category or the name of a dish, in English, Dutch and German.
_WORDS = {
    "soup": "soup soep suppe ramen bouillon broth",
    "pasta": "pasta spaghetti lasagne lasagna macaroni penne orzo gnocchi noodles noedels nudeln ravioli",
    "rice": "rice rijst reis risotto paella biryani nasi pilaf",
    "curry": "curry curries dal dhal daal paneer masala korma",
    "beans": "bean beans bonen bohnen groente groenten vegetables gemüse stew stoofpot eintopf chili lentils "
    "linzen linsen chickpeas kikkererwten wortels carrots",
    "tofu": "tofu tempeh",
    "wrap": "wrap wraps burger burgers taco tacos burrito falafel sandwich pita",
    "egg": "egg eggs ei eieren eier pancake pancakes pannenkoek pannenkoeken pfannkuchen omelet omelette "
    "shakshuka frittata",
    "pie": "pie pies quiche tart taart taarten torte pizza flammkuchen",
    "salad": "salad salads salade salades salat salate",
    "fish": "fish vis fisch salmon zalm lachs cod kabeljauw tuna tonijn garnalen shrimp",
    "dessert": "dessert desserts nagerecht toetje nachtisch cake kuchen tiramisu ijs tatin",
}
_KINDS = {word: kind for kind, words in _WORDS.items() for word in words.split()}


# The colour behind each drawing and that of the band with the name, so a kind of dish is known by its colours.
_LOOKS = {
    "soup": ("red", "black"),
    "pasta": ("yellow", "red"),
    "rice": ("black", "red"),
    "curry": ("yellow", "black"),
    "beans": ("white", "red"),
    "tofu": ("red", "yellow"),
    "wrap": ("black", "yellow"),
    "egg": ("white", "black"),
    "pie": ("yellow", "black"),
    "salad": ("white", "black"),
    "fish": ("black", "yellow"),
    "dessert": ("yellow", "red"),
}


def colours_of(kind: str | None, background: str | None, band: str | None) -> tuple[str, str]:
    """The colours of a poster: those the note asks for, and for the rest those of the kind of dish.

    When one of them is asked for and the other would be the same, that one takes the kind's second colour."""
    behind, below = _LOOKS.get(kind, ("yellow", "black"))
    if background and not band:
        return background, behind if below == background else below
    if band and not background:
        return below if behind == band else behind, band
    return background or behind, band or below


def kind_of(text: str) -> str | None:
    """The drawing for a category or the name of a dish: the first word that tells.

    Dutch and German write words together, and the end says what it is: "vissoep" is a soup."""
    for word in re.findall(r"[^\W\d_]+", text.casefold()):
        if word in _KINDS:
            return _KINDS[word]
        for fits in (word.endswith, word.startswith):
            found = [known for known in _KINDS if len(known) > 3 and fits(known)]
            if found:
                return _KINDS[max(found, key=len)]
    return None


class _Pen:
    """Draws in a picture of 400×212, placed and scaled into the poster.

    With `halo` it draws only a white edge around everything, for on black: the drawing itself comes over it."""

    def __init__(self, draw, x: float, y: float, scale: float, halo: bool = False):
        self.draw, self.x, self.y, self.scale, self.halo = draw, x, y, scale, halo

    def _at(self, points):
        return [(self.x + px * self.scale, self.y + py * self.scale) for px, py in points]

    def line(self, points, width: float, colour=_BLACK) -> None:
        if self.halo:
            colour, width = _WHITE, width + 9
        points = self._at(points)
        width = max(2, round(width * self.scale))
        r = (width - 1) / 2
        for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
            self.draw.line((x0, y0, x1, y1), fill=colour, width=width)
        for x, y in points:  # round ends and joints
            self.draw.ellipse((x - r, y - r, x + r, y + r), fill=colour)

    def shape(self, points, fill, width: float = 5) -> None:
        self.draw.polygon(self._at(points), fill=_WHITE if self.halo else fill)
        if width:
            self.line([*points, points[0]], width)

    def oval(self, x, y, rx, ry, fill, width: float = 0, turn: float = 0) -> None:
        self.shape(_arc(x, y, rx, ry, 0, 360, turn), fill, width)


def _arc(x, y, rx, ry, start, end, turn: float = 0) -> list[tuple[float, float]]:
    """Points on an oval; 0° is right and 90° is below."""
    steps = max(8, round(abs(end - start) / 6))
    a, points = turn * pi / 180, []
    for i in range(steps + 1):
        t = (start + (end - start) * i / steps) * pi / 180
        px, py = rx * cos(t), ry * sin(t)
        points.append((x + px * cos(a) - py * sin(a), y + px * sin(a) + py * cos(a)))
    return points


def _wave(x0, x1, y, height, waves) -> list[tuple[float, float]]:
    steps = max(8, int(waves * 10))
    return [
        (x0 + (x1 - x0) * i / steps, y - height * sin(2 * pi * waves * i / steps)) for i in range(steps + 1)
    ]


def _steam(pen, *places) -> None:
    for x, y in places:
        pen.line([(x + 6 * sin(i * pi / 6), y - i * 3) for i in range(13)], 6)


def _bowl_back(pen) -> None:
    pen.oval(200, 118, 114, 24, _WHITE, 5)


def _bowl_front(pen) -> None:
    pen.shape(_arc(200, 118, 114, 24, 180, 0) + _arc(200, 118, 114, 86, 0, 180), _WHITE)
    pen.line(_arc(200, 126, 100, 52, 20, 160), 8, _RED)


def _bowl(pen, content) -> None:
    pen.shape(_arc(200, 118, 114, 86, 0, 180), _WHITE)
    pen.line(_arc(200, 118, 100, 62, 24, 156), 8, _RED)
    _bowl_back(pen)
    pen.oval(200, 120, 97, 16, content)


def _plate(pen) -> None:
    pen.oval(200, 134, 136, 64, _WHITE, 5)
    pen.line(_arc(200, 134, 104, 46, 0, 360), 2, _BLACK)


def _soup(pen) -> None:
    _bowl(pen, _RED)
    pen.line(_wave(152, 248, 120, 5, 1.5), 5, _YELLOW)
    for x, y in ((180, 128), (224, 113), (262, 124)):
        pen.oval(x, y, 7, 3, _BLACK)
    _steam(pen, (160, 84), (200, 78), (240, 84))


def _pasta(pen) -> None:
    _plate(pen)
    pen.oval(200, 122, 84, 42, _YELLOW, 5)
    for rx, ry, start, end in ((66, 31, 150, 400), (48, 22, -40, 200), (74, 36, 20, 130)):
        pen.line(_arc(200, 122, rx, ry, start, end), 3, _BLACK)
    pen.oval(200, 106, 40, 19, _RED, 4)
    for x, y in ((186, 102), (208, 110), (216, 99)):
        pen.oval(x, y, 5, 3, _YELLOW)
    # A fork stands in it.
    pen.line([(262, 104), (296, 58)], 7)
    pen.line([(250, 108), (262, 104), (272, 116)], 5)


def _rice(pen) -> None:
    pen.line([(236, 92), (322, 68)], 6)
    pen.line([(220, 88), (312, 54)], 6)
    _bowl_back(pen)
    pen.shape(_arc(200, 122, 94, 66, 180, 360), _WHITE)
    for x, y, turn in (
        (150, 96, 1),
        (172, 78, -1),
        (196, 92, 1),
        (206, 68, 1),
        (226, 84, -1),
        (252, 98, 1),
        (176, 100, 1),
        (232, 102, -1),
        (138, 108, -1),
    ):
        pen.line([(x - 5, y + 3 * turn), (x + 5, y - 3 * turn)], 3, _BLACK)
    _bowl_front(pen)


def _curry(pen) -> None:
    _bowl(pen, _RED)
    pen.shape(_arc(152, 122, 46, 34, 180, 360) + _arc(152, 122, 46, 12, 0, 180), _WHITE, 4)
    for x, y in ((134, 108), (152, 98), (168, 110), (148, 118)):
        pen.line([(x - 4, y + 2), (x + 4, y - 2)], 3, _BLACK)
    for x, y in ((220, 116), (248, 124), (270, 114)):
        pen.shape([(x - 9, y - 6), (x + 9, y - 6), (x + 9, y + 5), (x - 9, y + 5)], _YELLOW, 3)
    _steam(pen, (218, 86), (256, 86))


def _beans(pen) -> None:
    _bowl_back(pen)
    pen.oval(200, 116, 96, 20, _RED)
    for x, y, colour, turn in (
        (136, 104, _WHITE, -20),
        (264, 104, _RED, 20),
        (168, 88, _RED, 15),
        (232, 88, _WHITE, -15),
        (200, 74, _YELLOW, 10),
        (200, 106, _WHITE, 0),
        (166, 116, _YELLOW, 20),
        (234, 116, _RED, -15),
    ):
        pen.oval(x, y, 23, 14, colour, 4, turn)
        pen.line(_arc(x, y - 4, 7, 5, 20, 160), 3, _BLACK)
    _bowl_front(pen)


def _tofu(pen) -> None:
    _plate(pen)

    def cube(x, y, s, front):
        d = s * 0.4
        pen.shape([(x, y), (x + d, y - d), (x + s + d, y - d), (x + s, y)], _WHITE, 4)
        pen.shape([(x + s, y), (x + s + d, y - d), (x + s + d, y + s - d), (x + s, y + s)], _RED, 4)
        pen.shape([(x, y), (x + s, y), (x + s, y + s), (x, y + s)], front, 4)

    cube(116, 108, 46, _YELLOW)
    cube(216, 108, 46, _YELLOW)
    cube(166, 66, 46, _YELLOW)
    for x, y in ((128, 122), (148, 138), (230, 138), (248, 120), (180, 84), (198, 98)):
        pen.oval(x, y, 4, 3, _BLACK)
    pen.line(_wave(140, 262, 174, 5, 2.5), 5, _RED)


def _wrap(pen) -> None:
    """A burger."""
    pen.shape([(94, 170), (306, 170), (300, 194), (284, 203), (116, 203), (100, 194)], _YELLOW)
    pen.shape(_arc(106, 156, 14, 14, 90, 270) + _arc(294, 156, 14, 14, -90, 90), _BLACK)
    pen.shape([(92, 126), (308, 126), (268, 134), (240, 156), (212, 134), (92, 134)], _YELLOW, 4)
    pen.shape(_arc(104, 122, 10, 9, 90, 270) + _arc(296, 122, 10, 9, -90, 90), _RED, 4)
    pen.shape([(84, 100), (316, 100), *reversed(_wave(84, 316, 114, 7, 5))], _WHITE, 4)
    pen.shape(_arc(200, 100, 110, 62, 180, 360), _YELLOW)
    for x, y in ((150, 72), (182, 56), (214, 66), (248, 74), (178, 82), (222, 86)):
        pen.oval(x, y, 7, 4, _WHITE, 2, -15)


def _egg(pen) -> None:
    pen.line([(286, 114), (372, 74)], 20, _BLACK)
    pen.oval(186, 134, 124, 66, _BLACK, 5)
    pen.oval(186, 130, 106, 52, _RED)
    blob = [
        (186 + (74 + 9 * sin(5 * a)) * cos(a), 130 + (38 + 5 * sin(3 * a)) * sin(a))
        for a in (i * pi / 36 for i in range(72))
    ]
    pen.shape(blob, _WHITE, 4)
    pen.oval(192, 124, 27, 18, _YELLOW, 4)
    pen.line(_arc(192, 124, 17, 10, 190, 260), 4, _WHITE)
    _steam(pen, (160, 72), (212, 72))


def _pie(pen) -> None:
    pen.shape([(76, 122), (324, 122), (292, 200), (108, 200)], _WHITE)
    for i in range(1, 10):
        pen.line([(76 + i * 24.8, 136), (108 + i * 18.4, 194)], 3, _BLACK)
    pen.oval(200, 116, 130, 42, _YELLOW, 5)
    pen.oval(200, 114, 106, 30, _RED, 4)
    for x in (-60, -20, 20, 60):
        half = 28 * (1 - (x / 106) ** 2) ** 0.5
        pen.line([(200 + x - 10, 114 + half), (200 + x + 10, 114 - half)], 9, _YELLOW)
    for y in (-10, 10):
        half = 104 * (1 - (y / 30) ** 2) ** 0.5
        pen.line([(200 - half, 114 + y), (200 + half, 114 + y)], 7, _YELLOW)
    _steam(pen, (168, 62), (232, 62))


def _salad(pen) -> None:
    _bowl_back(pen)

    def leaf(x, y, length, turn, colour):
        a = turn * pi / 180
        side = [(length * i / 12, length * 0.3 * sin(pi * i / 12)) for i in range(13)]
        outline = side + [(px, -py) for px, py in reversed(side)]
        pen.shape(
            [(x + px * cos(a) - py * sin(a), y + px * sin(a) + py * cos(a)) for px, py in outline], colour, 4
        )
        pen.line([(x, y), (x + length * 0.75 * cos(a), y + length * 0.75 * sin(a))], 3, _BLACK)

    for x, length, turn, colour in (
        (150, 76, -140, _WHITE),
        (250, 76, -40, _WHITE),
        (176, 84, -112, _YELLOW),
        (226, 84, -66, _YELLOW),
        (200, 88, -90, _WHITE),
    ):
        leaf(x, 124, length, turn, colour)
    for x in (142, 256):
        pen.oval(x, 104, 24, 22, _RED, 4)
        pen.line(_arc(x, 104, 14, 12, 190, 260), 4, _WHITE)
    pen.oval(200, 102, 27, 22, _WHITE, 4)
    for turn in range(0, 360, 60):
        pen.oval(200 + 12 * cos(turn * pi / 180), 102 + 10 * sin(turn * pi / 180), 3, 3, _BLACK)
    _bowl_front(pen)


def _fish(pen) -> None:
    pen.oval(200, 134, 164, 66, _WHITE, 5)
    pen.shape([(264, 128), (322, 92), (308, 130), (322, 168)], _RED)
    pen.shape([(170, 98), (206, 74), (228, 102)], _RED)
    pen.shape(_arc(180, 182, 122, 92, 222, 318) + _arc(180, 78, 122, 92, 42, 138), _YELLOW)
    pen.line(_arc(104, 130, 32, 36, -58, 58), 4, _BLACK)
    pen.oval(116, 122, 7, 7, _BLACK)
    for x, y in ((166, 120), (196, 120), (226, 122), (181, 142), (211, 142)):
        pen.line(_arc(x, y, 9, 9, -70, 70), 3, _BLACK)


def _dessert(pen) -> None:
    """A slice of cake."""
    pen.oval(200, 184, 140, 20, _WHITE, 5)
    pen.shape([(96, 96), (296, 96), (296, 184), (96, 184)], _YELLOW)
    pen.shape([(96, 130), (296, 130), (296, 150), (96, 150)], _RED, 4)
    pen.shape([(96, 96), (254, 56), (296, 96)], _WHITE)
    pen.shape([(96, 96), (296, 96), *reversed(_wave(96, 296, 108, 6, 4))], _WHITE, 4)
    pen.line([(238, 52), (250, 30)], 4)
    pen.oval(236, 62, 16, 15, _RED, 4)


def _empty(pen) -> None:
    pen.oval(200, 126, 84, 76, _WHITE, 5)
    pen.line(_arc(200, 126, 56, 50, 0, 360), 3, _BLACK)
    pen.line([(82, 100), (82, 200)], 8)
    pen.line([(66, 54), (66, 84), (72, 96), (82, 100), (92, 96), (98, 84), (98, 54)], 5)
    pen.line([(82, 54), (82, 98)], 5)
    pen.line([(318, 128), (318, 200)], 8)
    pen.shape([(314, 54), (326, 62), (332, 86), (332, 128), (314, 128)], _WHITE)


_DRAWINGS = {
    "soup": _soup,
    "pasta": _pasta,
    "rice": _rice,
    "curry": _curry,
    "beans": _beans,
    "tofu": _tofu,
    "wrap": _wrap,
    "egg": _egg,
    "pie": _pie,
    "salad": _salad,
    "fish": _fish,
    "dessert": _dessert,
}


def draw_dish(draw, kind: str | None, box, background) -> None:
    """The drawing in the middle of this box; a plate when the kind is not known, nothing without room for it."""
    x0, y0, x1, y1 = box
    scale = min((x1 - x0) / 344, (y1 - y0) / 212)  # nothing is drawn in the outer 28 of its 400
    if scale < 0.25:
        return
    x, y = x0 + (x1 - x0 - 400 * scale) / 2, y0 + (y1 - y0 - 212 * scale) / 2
    for halo in (True, False) if background == _BLACK else (False,):
        _DRAWINGS.get(kind, _empty)(_Pen(draw, x, y, scale, halo))
