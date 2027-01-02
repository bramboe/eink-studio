"""Wheelie bins: a dark bin whose lid and sign say what goes in it."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from . import templates as t

WIDE = 0.68  # the width of a bin, for a height of 1

# What waste is called, in English, Dutch and German, with the ink of its lid and the sign on the bin.
_WASTE = (
    (t._YELLOW, "bottle", "pmd plastic pbd recycl verpakking verpackung gelb packag"),
    (t._WHITE, "sheet", "papier paper karton cardboard oud-papier"),
    (t._RED, "leaf", "gft gf+e bio groen tuin organic garden food compost gemüse"),
    (t._BLACK, "bag", "rest grijs residual refuse general rubbish garbage trash müll hausmüll"),
    (t._WHITE, "jar", "glas glass"),
    (t._WHITE, "shirt", "textiel textile"),
    (t._WHITE, "", "grof bulky kerstb christmas chemisch hazard afval waste"),
)


def _kind(name: str) -> tuple[tuple[int, int, int], str] | None:
    low = name.lower()
    return next(((lid, sign) for lid, sign, words in _WASTE if any(w in low for w in words.split())), None)


def waste_ink(name: str) -> tuple[int, int, int] | None:
    """The ink for the lid of a bin with this waste. None: this does not look like waste."""
    found = _kind(name)
    return found[0] if found else None


class _Pen:
    """Draws on a mask in units of the height of the shape; `on` False takes away."""

    def __init__(self, draw: ImageDraw.ImageDraw, unit: float):
        self._draw, self._unit = draw, unit

    def _at(self, points):
        return [(x * self._unit, y * self._unit) for x, y in points]

    def polygon(self, *points, on: bool = True) -> None:
        self._draw.polygon(self._at(points), fill=255 * on)

    def ellipse(self, x0, y0, x1, y1, on: bool = True) -> None:
        self._draw.ellipse([v * self._unit for v in (x0, y0, x1, y1)], fill=255 * on)

    def box(self, x0, y0, x1, y1, radius: float = 0, on: bool = True) -> None:
        corners = [v * self._unit for v in (x0, y0, x1, y1)]
        self._draw.rounded_rectangle(corners, radius * self._unit, fill=255 * on)

    def line(self, *points, width: float, on: bool = True) -> None:
        thick = max(1, round(width * self._unit))
        self._draw.line(self._at(points), fill=255 * on, width=thick, joint="curve")
        for x, y in points:
            self.ellipse(x - width / 2, y - width / 2, x + width / 2, y + width / 2, on=on)


_FINER = 8  # the mask is so many times larger, so curves come out smooth in whole pixels


def _stamp(draw, x: float, y: float, width: float, height: float, paint, fill) -> None:
    """One ink, without the in-between colours that the panel would turn into another ink."""
    k = t._RES.get()
    size = (max(1, round(width * k)), max(1, round(height * k)))
    mask = Image.new("L", (size[0] * _FINER, size[1] * _FINER), 0)
    paint(_Pen(ImageDraw.Draw(mask), size[1] * _FINER))
    mask = mask.resize(size, Image.Resampling.BOX).point(lambda v: 255 if v >= 128 else 0)
    target = draw if k == 1 else draw._draw
    target.bitmap((round(x * k), round(y * k)), mask.convert("1"), fill=fill)


# ---------- the signs, in a box of 1 by 1 ----------
def _leaf(pen: _Pen) -> None:
    # Two arcs from the tip, top right, to the stem.
    tip, foot, edge = (0.93, 0.07), (0.2, 0.8), []
    for side in (1, -1):
        for step in range(25):
            at = step / 24 if side == 1 else 1 - step / 24
            bulge = side * 0.3 * math.sin(math.pi * at) ** 0.8
            x = tip[0] + (foot[0] - tip[0]) * at
            y = tip[1] + (foot[1] - tip[1]) * at
            edge.append((x + bulge * 0.72, y + bulge * 0.72))
    pen.polygon(*edge)
    pen.line((0.07, 0.93), (0.3, 0.7), width=0.085)
    pen.line((0.3, 0.7), (0.72, 0.28), width=0.06, on=False)
    pen.line((0.44, 0.56), (0.44, 0.36), width=0.05, on=False)
    pen.line((0.44, 0.56), (0.64, 0.56), width=0.05, on=False)


def _sheet(pen: _Pen) -> None:
    pen.polygon((0.16, 0.04), (0.62, 0.04), (0.84, 0.26), (0.84, 0.96), (0.16, 0.96))
    pen.line((0.6, 0.05), (0.6, 0.28), (0.83, 0.28), width=0.05, on=False)
    for y in (0.46, 0.62, 0.78):
        pen.line((0.31, y), (0.69, y), width=0.065, on=False)


def _bottle(pen: _Pen) -> None:
    pen.box(0.38, 0.02, 0.62, 0.13, 0.02)
    pen.polygon((0.41, 0.17), (0.59, 0.17), (0.6, 0.25), (0.74, 0.42), (0.26, 0.42), (0.4, 0.25))
    pen.box(0.26, 0.36, 0.74, 0.98, 0.07)
    for y in (0.53, 0.75):
        pen.line((0.24, y), (0.76, y), width=0.05, on=False)


def _jar(pen: _Pen) -> None:
    pen.box(0.22, 0.04, 0.78, 0.19, 0.03)
    pen.box(0.16, 0.24, 0.84, 0.97, 0.12)
    pen.box(0.3, 0.46, 0.7, 0.78, 0.03, on=False)


def _bag(pen: _Pen) -> None:
    pen.polygon((0.34, 0.03), (0.5, 0.1), (0.66, 0.03), (0.59, 0.22), (0.41, 0.22))
    pen.polygon((0.42, 0.28), (0.58, 0.28), (0.8, 0.5), (0.5, 0.7), (0.2, 0.5))
    pen.ellipse(0.1, 0.38, 0.9, 0.98)
    pen.box(0.16, 0.7, 0.84, 0.97, 0.1)


def _shirt(pen: _Pen) -> None:
    pen.polygon((0.3, 0.1), (0.7, 0.1), (0.98, 0.34), (0.82, 0.52), (0.72, 0.44), (0.72, 0.93))
    pen.polygon((0.72, 0.93), (0.28, 0.93), (0.28, 0.44), (0.18, 0.52), (0.02, 0.34), (0.3, 0.1))
    pen.polygon((0.3, 0.1), (0.72, 0.44), (0.72, 0.93), (0.28, 0.93))
    pen.ellipse(0.38, -0.04, 0.62, 0.2, on=False)


_SIGNS = {"leaf": _leaf, "sheet": _sheet, "bottle": _bottle, "jar": _jar, "bag": _bag, "shirt": _shirt}


# ---------- the bin, 0.68 wide and 1 high ----------
def _wheels(pen: _Pen) -> None:
    pen.box(0.1, 0.84, 0.2, 1, 0.04)
    pen.box(0.48, 0.84, 0.58, 1, 0.04)


def _body(pen: _Pen) -> None:
    pen.polygon((0.05, 0.2), (0.63, 0.2), (0.56, 0.94), (0.12, 0.94))


def _lid(grow: float):
    def paint(pen: _Pen) -> None:
        pen.polygon((0.1 - grow, 0.045 - grow), (0.58 + grow, 0.045 - grow), (0.66, 0.16), (0.02, 0.16))
        pen.box(0.02 - grow, 0.1, 0.66 + grow, 0.18 + grow, 0.02)

    return paint


def draw_bin(draw, x: float, y: float, height: float, name: str, ink, paper) -> None:
    """A bin for this waste, `height` high. Small ones have no sign: it would be a blot."""
    lid, sign = _kind(name) or (t._WHITE, "")
    width = WIDE * height
    _stamp(draw, x, y, width, height, _wheels, ink)
    _stamp(draw, x, y, width, height, _body, ink)
    _stamp(draw, x, y, width, height, _lid(0.02), ink)
    if lid in (ink, t._BLACK):  # a line keeps it apart from the bin
        _stamp(draw, x, y, width, height, lambda pen: pen.box(0, 0.2, WIDE, 0.215), paper)
    else:
        _stamp(draw, x, y, width, height, _lid(-0.008), lid)
    if sign and height >= 50:
        side = height * 0.4
        _stamp(draw, x + (width - side) / 2, y + height * 0.36, side, side, _SIGNS[sign], paper)
