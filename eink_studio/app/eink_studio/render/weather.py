"""The ready-made weather designs: five layouts in the panel's four inks."""

from __future__ import annotations

import re
from contextlib import suppress

from . import templates as t
from .words import word

_WET = {"rainy", "pouring", "lightning-rainy", "snowy", "snowy-rainy", "hail"}
# Weather to be warned of: these skies, gusts from this speed, or this much rain in a step of hours or in a day.
_SEVERE = {"exceptional", "lightning", "lightning-rainy", "hail", "pouring"}
STORM = 75  # km/h
_MUCH, _MUCH_IN_A_DAY = 10, 25  # mm
# From the worst weather down. Sun and clouds are not here: they never hide what else a step has.
_WORST = (
    "exceptional",
    "lightning-rainy",
    "lightning",
    "hail",
    "pouring",
    "snowy-rainy",
    "snowy",
    "rainy",
    "windy-variant",
    "windy",
    "fog",
)
_MIDDLE = {"valign": "middle"}
_CENTRE = {"align": "center", "valign": "middle"}


def worst(skies: list[str]) -> str:
    """What to show for a step of several hours: the worst weather in it, or how it starts when nothing is bad."""
    return min(skies, key=lambda sky: _WORST.index(sky) if sky in _WORST else len(_WORST))


def mood(sky: str) -> tuple[int, int, int]:
    """The ink that suits this weather: yellow for sun, red for danger, black for night and rain."""
    if sky in ("sunny", "partlycloudy"):
        return t._YELLOW
    if sky == "exceptional" or sky.startswith("lightning"):
        return t._RED
    return t._WHITE if sky.startswith("snowy") or sky in ("hail", "fog") else t._BLACK


def _icon(draw, sky: str, x: float, y: float, s: float, paper) -> None:
    """The drawing of this weather, in inks that stand out on this paper."""
    yellow = paper == t._YELLOW
    t._weather_icon(
        draw,
        sky,
        x,
        y,
        s,
        t._text_on(paper),
        paper,
        cloud=t._WHITE,
        sun=t._WHITE if yellow else t._YELLOW,
        bolt=t._RED if yellow else t._YELLOW,
        moon=t._YELLOW if paper in (t._BLACK, t._RED) else t._BLACK,
        alarm=t._WHITE if paper == t._RED else t._RED,
    )


def warning_ink(choice, *taken) -> tuple[int, int, int] | None:
    """The ink that warns: the chosen one, or another where the item already uses that. None: no warning."""
    if choice == "none":
        return None
    inks = (t._colour(choice, t._RED), t._YELLOW, t._RED, t._BLACK, t._WHITE)
    return next((ink for ink in inks if ink not in taken), inks[0])


def _step_icon(draw, row: list[str], x: float, y: float, s: float, paper, warn, pad: int = 4) -> None:
    """The drawing of a step, on the warning colour when there is something to be warned of."""
    if warn and is_severe(row):
        draw.rounded_rectangle((x - pad, y - 1, x + s + pad, y + s + 1), 5, fill=warn)
        paper = warn
    _icon(draw, row[1].lower(), x, y, s, paper)


def _put(draw, text, box, size: int, fill, least: int = 9, **how) -> None:
    t._fit(draw, text, tuple(int(v) for v in box), size=size, min_size=least, fill=fill, **how)


def _halo(draw, text, box, size: int, ink, paper) -> None:
    """Text that stays readable where a line runs behind it."""
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        moved = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
        _put(draw, text, moved, size, paper, **_CENTRE)
    _put(draw, text, box, size, ink, **_CENTRE)


def _number(text: str) -> int | None:
    with suppress(ValueError, AttributeError):
        return int(re.match(r"-?\d+", text)[0]) if re.match(r"-?\d+", text) else None
    return None


def _degrees(row: list[str]) -> str:
    return f"{row[2]} / {row[3]}" if row[3] else row[2]


def _is_wet(row: list[str]) -> bool:
    chance = re.fullmatch(r"(\d+)%", row[4])
    if chance:
        return int(chance[1]) >= 50
    return row[1].lower() in _WET or row[4] != ""


def _danger(row: list[str]) -> str:
    """The name of the severe weather in this step, "" without. Gusts have a line of their own."""
    amount = re.fullmatch(r"(\d+(?:\.\d+)?) mm", row[4])
    sky = row[1].lower()
    if sky in _SEVERE:
        return t._condition(sky)
    if amount and float(amount[1]) >= (_MUCH if ":" in row[0] else _MUCH_IN_A_DAY):
        return t._condition(sky if sky.startswith("snowy") else "pouring")
    return ""


def is_severe(row: list[str]) -> bool:
    return bool(_danger(row)) or (_number(row[5]) or 0) >= STORM


def _soon(rows: list[list[str]]) -> list[list[str]]:
    """The steps near enough to warn of with the whole screen: about six hours, and of a week only today."""
    if rows and ":" not in rows[0][0]:
        return [row for row in rows if row[0] == word("Today")]
    return rows if len(rows) <= 3 else rows[:2]


def is_warned(values: dict, rows: list[list[str]]) -> bool:
    """Whether the weather is severe, now or soon."""
    now = t._sky(values.get("condition")) in _SEVERE or (_number(str(values.get("gust") or "")) or 0) >= STORM
    return now or any(is_severe(row) for row in _soon(rows))


def _moment(when: str) -> str:
    return word("today") if when == word("Today") else word("around {}" if ":" in when else "on {}", when)


def gusts(now, rows: list[list[str]]) -> str:
    """The strongest gusts, now or in these steps, and when. Nothing when none are strong."""
    speeds = [_number(row[5]) or 0 if len(row) > 5 else 0 for row in rows]
    here, top = _number(str(now or "")) or 0, max(speeds, default=0)
    if not here and not top:
        return ""
    if here >= top:
        return word("Gusts {}", f"{here} km/h")
    return word("Gusts {}", f"{top} km/h {_moment(rows[speeds.index(top)][0])}")


def said(values: dict, rows: list[list[str]], narrow: bool) -> str:
    """The weather now in words, or the severe weather that is coming, with strong gusts. Where there is room for
    one, the gusts: the drawings already tell the rest."""
    words, wind = t._condition(values.get("condition")), gusts(values.get("gust"), rows)
    coming = next((row for row in _soon(rows) if _danger(row)), None)
    if coming and t._sky(values.get("condition")) not in _SEVERE:
        words = f"{_danger(coming)} {_moment(coming[0])}"
    return wind if wind and narrow else " · ".join(part for part in (words, wind) if part)


def summary(rows: list[list[str]], now_gust="") -> list[str]:
    """What matters in one glance: when it storms or gets wet, and strong gusts or else the warmest moment."""
    if not rows:
        return [word("No forecast yet")]
    wet = next((row for row in rows if _is_wet(row)), None)
    lines = [word("No rain expected")]
    if wet:
        lines = [word("Snow {}" if wet[1].lower().startswith("snowy") else "Rain {}", _moment(wet[0]))]
    severe = next((row for row in rows if _danger(row)), None)
    if severe:
        lines = [f"{_danger(severe)} {_moment(severe[0])}"]
    if wind := gusts(now_gust, rows):
        return [*lines, wind]
    known = [(value, row) for row in rows if (value := _number(row[2])) is not None]
    if len({value for value, _ in known}) > 1:
        warmest = max(known, key=lambda pair: pair[0])[1]
        lines.append(word("Warmest {}", f"{warmest[2]} {_moment(warmest[0])}"))
    return lines


def draw_weather(draw, design: str, values: dict, rows, ink, paper, header, header_ink, accent, warn) -> bool:
    """Draw this design. False when it does not fit here; the classic layout does then."""
    W, H = t._dims()  # noqa: N806
    layout = _LAYOUTS.get(design)
    if layout is None or not rows or W < 280 or H < 220:
        return False
    if layout in (_curve, _bars) and (len(rows) < 2 or any(_number(row[2]) is None for row in rows)):
        layout = _now
    now = {
        "place": t._safe(word(values.get("location") or "Weather"), 80),
        "warm": t._safe(values.get("temperature"), 12),
        "sky": t._sky(values.get("condition")),
        "words": said(values, rows, W < 340 or layout is _now),
        "gust": values.get("gust"),
        "warn": warn,
    }
    layout(draw, now, rows, ink, paper, header, header_ink, accent)
    return True


def _title(draw, now: dict, header, ink) -> int:
    """A bar with the place on the left and the weather now on the right. Returns where it ends."""
    W, _ = t._dims()  # noqa: N806
    draw.rectangle((0, 0, W, 51), fill=header)
    _put(draw, now["warm"], (W - 78, 4, W - 14, 48), 32, ink, 14, align="right", **_MIDDLE)
    _icon(draw, now["sky"], W - 122, 5, 42, header)
    _put(draw, now["place"], (14, 5, W - 130, 29), 20, ink, 12, **_MIDDLE)
    _put(draw, now["words"], (14, 28, W - 130, 47), 14, ink, 10, **_MIDDLE)
    return 52


def _now(draw, now: dict, rows, ink, paper, header, header_ink, accent) -> None:
    """The weather now, large on its own colour, with the steps in a list beside or below it."""
    W, H = t._dims()  # noqa: N806
    if W > H:
        side = 168
        draw.rectangle((0, 0, side - 1, H), fill=header)
        _put(draw, now["place"], (12, 8, side - 12, 32), 18, header_ink, 11, **_CENTRE)
        _icon(draw, now["sky"], (side - 104) / 2, 38, 104, header)
        _put(draw, now["warm"], (8, H - 146, side - 8, H - 62), 78, header_ink, 30, **_CENTRE)
        words = (10, H - 56, side - 10, H - 12)
        _put(draw, now["words"], words, 20, header_ink, 12, max_lines=2, **_CENTRE)
        left, top = side, 0
    else:
        left, top = 0, 148
        draw.rectangle((0, 0, W, top - 1), fill=header)
        _icon(draw, now["sky"], 14, 24, 104, header)
        _put(draw, now["place"], (134, 10, W - 12, 34), 18, header_ink, 11, **_MIDDLE)
        _put(draw, now["warm"], (134, 34, W - 12, 110), 72, header_ink, 30, **_MIDDLE)
        _put(draw, now["words"], (134, 110, W - 12, 140), 20, header_ink, 11, max_lines=2, **_MIDDLE)
    if header == paper:  # white on white: a line keeps them apart
        line = (left, 0, left, H) if left else (0, top, W, top)
        draw.line(line, fill=ink, width=2)
    height = (H - top) / len(rows)
    size = min(22, max(15, int(height * 0.42)))
    for index, row in enumerate(rows):
        y = top + index * height
        if index:
            draw.line((left + 12, y, W - 12, y), fill=ink, width=1)
        art = min(height - 6, 44)
        x, room = left + 12, W - left - 24
        _put(draw, row[0], (x, y, x + room * 0.27, y + height), size, ink, **_MIDDLE)
        _step_icon(draw, row, x + room * 0.41 - art / 2, y + (height - art) / 2, art, paper, now["warn"])
        start = x + room * 0.41 + art / 2 + 8
        wet = room * 0.27 if row[4] else 0
        _put(draw, _degrees(row), (start, y, W - 14 - wet, y + height), size, ink, **_MIDDLE)
        if wet:
            _put(
                draw,
                row[4],
                (W - 12 - wet, y, W - 12, y + height),
                min(size, 16),
                ink,
                align="right",
                **_MIDDLE,
            )


def _poster(draw, now: dict, rows, ink, paper, header, header_ink, accent) -> None:
    """One colour, one number, and what you need to know, readable from across the room."""
    W, H = t._dims()  # noqa: N806
    draw.rectangle((0, 0, W, H), fill=header)
    band = 74
    lines = summary(rows, now["gust"])
    if W > H:
        _put(draw, now["place"], (18, 10, W - 18, 34), 19, header_ink, 12, **_MIDDLE)
        _put(draw, now["warm"], (16, 34, 232, H - band - 56), 124, header_ink, 40, **_MIDDLE)
        size = min(150, H - band - 88)
        _icon(draw, now["sky"], W - size - 22, 32, size, header)
        y, left = H - band - 56, 18
    else:
        _put(draw, now["place"], (16, 10, W - 16, 34), 19, header_ink, 12, **_CENTRE)
        _icon(draw, now["sky"], (W - 130) / 2, 40, 130, header)
        _put(draw, now["warm"], (12, 168, W - 12, H - band - 58), 104, header_ink, 40, **_CENTRE)
        y, left = H - band - 56, 16
    for index, line in enumerate(lines[:2]):
        centre = {} if W > H else {"align": "center"}
        _put(
            draw,
            line,
            (left, y + index * 25, W - left, y + 25 + index * 25),
            21,
            header_ink,
            12,
            **centre,
            **_MIDDLE,
        )
    draw.rectangle((0, H - band, W, H), fill=paper)
    if paper == header:
        draw.line((0, H - band, W, H - band), fill=ink, width=2)
    room = 4 if len(rows) == 8 else min(len(rows), 7 if W > H else 5)
    step = 2 if len(rows) == 8 else 1  # a day: every six hours
    shown = rows[::step][:room]
    width = W / len(shown)
    for index, row in enumerate(shown):
        x = index * width
        part, on, text = rows[index * step : (index + 1) * step], paper, ink
        if now["warn"] and any(is_severe(one) for one in part):
            on, text = now["warn"], t._text_on(now["warn"])
            draw.rectangle((round(x), H - band, round(x + width) - 1, H), fill=on)
            if on == header:  # keeps it apart from the colour above it
                draw.line((x, H - band, x + width, H - band), fill=text, width=2)
        _put(draw, row[0], (x + 2, H - band + 4, x + width - 2, H - band + 20), 14, text, **_CENTRE)
        sky = worst([one[1].lower() for one in part])
        _icon(draw, sky, x + width / 2 - 15, H - band + 21, 30, on)
        _put(draw, row[2], (x + 2, H - 22, x + width - 2, H - 4), 16, text, **_CENTRE)


def _cards(draw, now: dict, rows, ink, paper, header, header_ink, accent) -> None:
    """A card for every step; the warmest is marked in red."""
    W, H = t._dims()  # noqa: N806
    top = _title(draw, now, header, header_ink)
    count = len(rows)
    columns = count if count <= 3 else 4 if W > H else 3 if count == 7 else 2
    if W < H and count <= 3:
        columns = 1
    lines = -(-count // columns)
    gap = 8
    height = (H - top - gap * (lines + 1)) / lines
    known = [_number(row[2]) for row in rows]
    peak = max((v for v in known if v is not None), default=None)
    mark = peak is not None and len(set(known)) > 1
    for index, row in enumerate(rows):
        line = index // columns
        in_line = min(columns, count - line * columns)  # a shorter last line gets wider cards
        width = (W - gap * (in_line + 1)) / in_line
        x = gap + (index % columns) * (width + gap)
        y = top + gap + line * (height + gap)
        card = now["warn"] if now["warn"] and is_severe(row) else accent
        on_card = t._text_on(card)
        draw.rounded_rectangle((x, y, x + width, y + height), 9, fill=card)
        if card == paper:
            draw.rounded_rectangle((x, y, x + width, y + height), 9, outline=ink, width=2)
        hot = mark and known[index] == peak
        warm = on_card if not hot or card == t._RED else t._RED
        if width > height * 1.35:  # a wide card: the drawing beside the numbers
            art = min(height - 14, width * 0.42, 84)
            _icon(draw, row[1].lower(), x + 10, y + (height - art) / 2, art, card)
            left, right, each = x + art + 18, x + width - 8, (height - 8) / 3
            size = int(min(26, each * 0.78))
            _put(draw, row[0], (left, y + 4, right, y + 4 + each), int(size * 0.8), on_card, **_MIDDLE)
            _put(draw, _degrees(row), (left, y + 4 + each, right, y + 4 + 2 * each), size, warm, **_MIDDLE)
            wet = (left, y + 4 + 2 * each, right, y + height - 4)
            _put(draw, row[4], wet, int(size * 0.75), on_card, **_MIDDLE)
            continue
        big = height > 160
        label, number, small = (20, 34, 17) if big else (14, 21, 13)
        _put(draw, row[0], (x + 4, y + 4, x + width - 4, y + label + 8), label, on_card, **_CENTRE)
        foot = small + 5
        art = min(width - 16, height - label - number - foot - 16)
        _icon(draw, row[1].lower(), x + (width - art) / 2, y + label + 9, art, card)
        base = y + height - foot - 3
        _put(draw, _degrees(row), (x + 4, base - number - 4, x + width - 4, base), number, warm, **_CENTRE)
        _put(draw, row[4], (x + 4, base, x + width - 4, y + height - 3), small, on_card, **_CENTRE)


def _curve(draw, now: dict, rows, ink, paper, header, header_ink, accent) -> None:
    """The temperature as a line over a coloured area; a week shows the room between day and night."""
    W, H = t._dims()  # noqa: N806
    top = _title(draw, now, header, header_ink)
    count, width = len(rows), W / len(rows)
    warm = [_number(row[2]) for row in rows]
    cold = [_number(row[3]) for row in rows]
    band = all(value is not None for value in cold)
    low, high = min(cold if band else warm), max(warm)
    art = min(38, width - 8)
    foot = H - 40
    ceiling, floor = top + art + 30, foot - (24 if band else 20)
    if W < H:
        art = min(44, width - 4)

    def spot(index: int, value: int) -> tuple[float, float]:
        share = (value - low) / (high - low) if high > low else 0.5
        return (index + 0.5) * width, floor - share * (floor - ceiling)

    line = [spot(i, value) for i, value in enumerate(warm)]
    edges = [(0, line[0][1]), *line, (W, line[-1][1])]
    under = [spot(i, value) for i, value in enumerate(cold)] if band else []
    lower = [(0, under[0][1]), *under, (W, under[-1][1])] if band else [(0, foot), (W, foot)]
    draw.polygon([*edges, *reversed(lower)], fill=accent)
    for path in (edges, lower) if band else (edges,):
        for a, b in zip(path, path[1:]):
            draw.line((*a, *b), fill=ink, width=3)
    draw.line((0, foot, W, foot), fill=ink, width=2)
    peak = warm.index(max(warm)) if high > low else None
    for index, row in enumerate(rows):
        x, y = line[index]
        left, right = index * width + 1, (index + 1) * width - 1
        _step_icon(draw, row, x - art / 2, top + 3, art, paper, now["warn"], pad=1)
        dot = t._RED if index == peak and t._RED not in (paper, accent) else paper
        r = 6 if index == peak else 4
        draw.ellipse((x - r, y - r, x + r, y + r), fill=dot, outline=ink, width=2)
        # Beside a steep line rather than across it, and with a little paper around what still touches it.
        before, after = line[max(0, index - 1)][1], line[min(count - 1, index + 1)][1]
        lean = -1 if after < y - 8 and before > y - 8 else 1 if before < y - 8 and after > y - 8 else 0
        near = lean * min(12, width * 0.28)
        near = min(W - 16, max(16, x + near)) - x  # never over the edge of the screen
        _halo(draw, row[2], (left + near, y - 25, right + near, y - 7), 17, ink, paper)
        if band:
            below = under[index][1]
            _halo(draw, row[3], (left, below + 4, right, below + 20), 14, ink, paper)
        _put(draw, row[0], (left, foot + 3, right, foot + 20), 14, ink, 9, **_CENTRE)
        _put(draw, row[4], (left, foot + 20, right, H - 2), 13, ink, 8, **_CENTRE)


def _bars(draw, now: dict, rows, ink, paper, header, header_ink, accent) -> None:
    """A bar per step, from the coldest to the warmest; the warmest one in red."""
    W, H = t._dims()  # noqa: N806
    top = _title(draw, now, header, header_ink) + 4
    warm = [_number(row[2]) for row in rows]
    cold = [_number(row[3]) for row in rows]
    band = all(value is not None for value in cold)
    low = min(cold) if band else min(warm) - max(1, (max(warm) - min(warm)) // 3)
    span = max(1, max(warm) - low)
    height = min(80, (H - top - 4) / len(rows))
    size = min(20 if W > H else 16, max(14, int(height * 0.5)))
    wide = W > H
    wet = any(row[4] for row in rows)
    number = int(size * 2.1)
    left = (116 if wide else 94) + (number if band else 0)
    right = W - number - 10 - ((66 if wide else 0) if wet else 0)
    for index, row in enumerate(rows):
        y = top + index * height
        art = min(height - 4, 40 if wide else 32)
        _put(draw, row[0], (10, y, 68 if wide else 56, y + height), size, ink, **_MIDDLE)
        x = (90 if wide else 74) - art / 2
        _step_icon(draw, row, x, y + (height - art) / 2, art, paper, now["warn"])
        start = left + ((cold[index] - low) / span if band else 0) * (right - left)
        end = max(start + 14, left + (warm[index] - low) / span * (right - left))
        thick = min(22, height * 0.5)
        middle = y + height / 2
        hot = warm[index] == max(warm) and len(set(warm)) > 1
        fill = t._RED if hot and paper != t._RED else accent
        box = (start, middle - thick / 2, end, middle + thick / 2)
        draw.rounded_rectangle(box, thick / 2, fill=fill, outline=ink, width=2)
        if band:
            _put(
                draw, row[3], (start - number, y, start - 5, y + height), size, ink, align="right", **_MIDDLE
            )
        _put(draw, row[2], (end + 5, y, end + 5 + number, y + height), size, ink, **_MIDDLE)
        if wet and wide:
            _put(draw, row[4], (W - 70, y, W - 8, y + height), 15, ink, align="right", **_MIDDLE)


_LAYOUTS = {"now": _now, "poster": _poster, "cards": _cards, "curve": _curve, "bars": _bars}
