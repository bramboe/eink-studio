"""The weather item for the next two hours: when it rains and how hard, from a line per five minutes."""

from __future__ import annotations

from ..rain import DRY
from . import templates as t
from .weather import _CENTRE, _MIDDLE, _put, _title, said
from .words import word

_MODERATE, _HEAVY, _TOP = 2.5, 10, 40  # mm per hour: where the bands of the chart begin, and its top
_GAP = 2  # dry steps of five minutes that do not end a shower


def rain_steps(value) -> list[tuple[str, float]]:
    """Lines of "13:05|3.9", as the live source fills them in. Empty when it is dry or not known."""
    steps = []
    for line in str(value or "").splitlines():
        when, _, amount = line.partition("|")
        try:
            steps.append((when.strip(), max(0.0, float(amount))))
        except ValueError:
            continue
    return steps if any(amount for _, amount in steps) else []


def pours(value) -> bool:
    """Whether heavy rain is coming."""
    return any(amount >= _HEAVY for _, amount in rain_steps(value))


def _height(amount: float) -> float:
    """How far up the chart: light, moderate and heavy rain each get a third, so a drizzle shows too."""
    for low, high, base in ((0, _MODERATE, 0), (_MODERATE, _HEAVY, 1), (_HEAVY, _TOP, 2)):
        if amount <= high:
            return (base + (amount - low) / (high - low)) / 3
    return 1.0


def _strength(amount: float) -> str:
    return word("Light" if amount < _MODERATE else "Moderate" if amount < _HEAVY else "Heavy")


def _showers(steps: list[tuple[str, float]]) -> list[tuple[int, int]]:
    """The first and last step of every shower."""
    found: list[tuple[int, int]] = []
    for index, (_, amount) in enumerate(steps):
        if not amount:
            continue
        if found and index - found[-1][1] <= _GAP + 1:
            found[-1] = (found[-1][0], index)
        else:
            found.append((index, index))
    return found


def rain_lines(steps: list[tuple[str, float]], snow: bool = False) -> list[str]:
    """When it rains, and how hard or when again."""
    if not steps:
        return [word("No rain in the next two hours")]
    showers = _showers(steps)
    first, last = showers[0]
    start, end = steps[first][0], steps[last + 1][0] if last + 1 < len(steps) else None
    if first == 0:
        when = word("until {}", end) if end else word("for the next two hours")
    else:
        when = word("from {} to {}", start, end) if end else word("from {}", start)
    lines = [word("Snow {}" if snow else "Rain {}", when)]
    if len(showers) > 1:
        lines.append(word("Again {}", word("from {}", steps[showers[1][0]][0])))
    else:
        peak = max(steps, key=lambda step: step[1])
        lines.append(word("{}, most around {}", _strength(peak[1]), peak[0]))
    return lines


def draw_rain(draw, values: dict, ink, paper, header, header_ink, accent) -> None:
    W, H = t._dims()  # noqa: N806
    low, wide = H < t._LOW, W >= 280
    place = t._safe(word(values.get("location") or "Weather"), 80)
    sky, warm = t._sky(values.get("condition")), t._safe(values.get("temperature"), 12)
    if wide and not low and (sky or warm):
        now = {"place": place, "warm": warm, "sky": sky, "words": said(values, [], W < 340)}
        top = _title(draw, now, header, header_ink)
    else:
        top = t._bar()
        draw.rectangle((0, 0, W, top - 1), fill=header)
        t._header(draw, place, fill=header_ink)
    if header == paper:
        draw.line((0, top, W, top), fill=ink, width=2)
    # Buienradar asks to be named wherever its data is shown.
    source = (8, H - 14, W - 8, H - 1)
    _put(draw, "Buienradar.nl", source, 11, ink, 9, align="right", **_MIDDLE)

    steps = rain_steps(values.get("rain"))
    if not steps:
        text = rain_lines([])[0] if values.get("rain") == DRY else word("No forecast yet")
        _put(draw, text, (16, top + 6, W - 16, H - 16), 20 if low else 34, ink, 13, max_lines=4, **_CENTRE)
        return
    lines = rain_lines(steps, sky.startswith("snowy"))
    margin = 14 if wide else 8
    size, y = (18, top + 3) if low else (27 if wide else 20, top + 8)
    _put(draw, lines[0], (margin, y, W - margin, y + size + 5), size, ink, 11, **_MIDDLE)
    y += size + 5
    if not low:
        _put(draw, lines[1], (margin, y, W - margin, y + 22), 17 if wide else 14, ink, 10, **_MIDDLE)
        y += 22
    _chart(draw, steps, (0, y + 6, W, H - 32), ink, paper, accent, labels=wide and not low)


def _chart(draw, steps, box, ink, paper, accent, *, labels: bool) -> None:
    """A bar per five minutes. Heavy rain is red."""
    x0, y0, x1, y1 = box
    left, right = x0 + (66 if labels else 8), x1 - 12
    height, width = y1 - y0, (right - left) / len(steps)
    for band, name in enumerate(("Light", "Moderate", "Heavy")):
        base = y1 - band * height / 3
        if labels:
            _put(draw, word(name), (x0 + 8, base - height / 3, left - 6, base), 13, ink, 9, **_MIDDLE)
        if band:
            for x in range(int(left), int(right), 7):
                draw.line((x, base, min(x + 2, right), base), fill=ink, width=1)
    for index, (_, amount) in enumerate(steps):
        if not amount:
            continue
        x = left + index * width
        peak = y1 - max(3, _height(amount) * height)
        fill = t._RED if amount >= _HEAVY and paper != t._RED else accent
        draw.rectangle((round(x), round(peak), round(x + width) - 1, y1), fill=fill, outline=ink, width=1)
    draw.line((left, y1, right, y1), fill=ink, width=2)
    every = 30 if right - left >= 180 else 60
    for index, (when, _) in enumerate(steps):
        if not when[-2:].isdigit() or int(when[-2:]) % every:
            continue
        x = left + index * width
        draw.line((x, y1, x, y1 + 4), fill=ink, width=2)
        if x + 20 <= x1:
            _put(draw, when, (max(x0, x - 24), y1 + 4, x + 24, y1 + 18), 13, ink, 9, **_CENTRE)
