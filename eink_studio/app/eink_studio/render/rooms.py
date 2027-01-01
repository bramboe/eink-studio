"""The temperature of every room on one scale. Each room has a comfort zone of its own, and its number stands where
it belongs on the scale: in the zone, or beside it on a colour when the room is too cold or too warm."""

from __future__ import annotations

from . import templates as t
from ..rooms import FAHRENHEIT, Room, read_readings, read_rooms
from .words import decimal, word

_MIDDLE = {"valign": "middle"}
_CENTRE = {"align": "center", "valign": "middle"}
_TOP = 30  # the bar with the temperature outside and the scale
_LEAST = 18  # a row less high than this has no room for a scale
# The scale is the same every day, so a room is always in about the same place. It grows with a room outside it,
# up to a point: one sensor in an oven must not press all the others together. Its number still tells the truth.
_SCALES = {False: (14, 24, 2, 4, 10, 30), True: (56, 76, 4, 8, 50, 86)}


def _put(draw, text, box, size: int, fill, least: int = 9, **how) -> None:
    t._fit(draw, text, tuple(int(v) for v in box), size=size, min_size=least, fill=fill, **how)


def _degrees(value: float | None) -> str:
    return "–" if value is None else decimal(f"{value:g}") + "°"


def _state(room: Room, value: float) -> str:
    if room.low is not None and value < room.low:
        return "cold"
    return "warm" if room.high is not None and value > room.high else "fine"


def _axis(values: list[float], fahrenheit: bool) -> tuple[int, int, int]:
    """Where the scale begins and ends, and the step between its numbers."""
    low, high, grow, tick, least, most = _SCALES[fahrenheit]
    while low > least and min(values, default=low) < low:
        low -= grow
    while high < most and max(values, default=high) > high:
        high += grow
    return low, high, tick


class _Inks:
    def __init__(self, values: dict, ink, paper) -> None:
        self.ink, self.paper = ink, paper
        self.zone = t._colour(values.get("zone_colour"), t._YELLOW)
        self.cold = t._colour(values.get("cold_colour"), t._BLACK)
        self.warm = t._colour(values.get("warm_colour"), t._RED)
        self.on_zone = t._text_on(self.zone)

    def tag(self, draw, box, state: str) -> tuple[int, int, int]:
        """The colour behind a number that is too cold or too warm. Returns the ink for the number on it."""
        colour = self.cold if state == "cold" else self.warm
        outline = self.ink if colour == self.paper else None
        draw.rounded_rectangle(
            tuple(int(v) for v in box), 6, fill=colour, outline=outline, width=2 if outline else 1
        )
        return t._text_on(colour)


def _names_size(draw, rooms: list[Room], width: float, most: int) -> int:
    """One size for all names, so none looks more important than another."""
    for size in range(most, 10, -1):
        if all(draw.textlength(room.name, font=t._font(size)) <= width for room in rooms):
            return size
    return 11


def draw_rooms(draw, values: dict, ink, paper) -> None:
    W, H = t._dims()  # noqa: N806 - the layout size, like W and H
    rooms, said = read_rooms(values.get("rooms")), read_readings(values.get("readings"))
    outdoor = str(values.get("outdoor") or "")
    outside = f"{word('Outside')} {_degrees(said.get(outdoor))}" if outdoor else word("Temperature")
    inks = _Inks(values, ink, paper)
    if not rooms:
        _put(draw, outside, (12, 6, W - 12, 34), 20, ink)
        _put(draw, word("No rooms yet"), (12, 40, W - 12, 70), 20, ink)
    elif W >= 280 and (H - _TOP - 4) / len(rooms) >= _LEAST:
        _scale(draw, rooms, said, outside, inks, values.get("unit") == FAHRENHEIT)
    else:
        _list(draw, rooms, said, outside, inks)


def _scale(draw, rooms: list[Room], said: dict, outside: str, inks: _Inks, fahrenheit: bool) -> None:
    W, H = t._dims()  # noqa: N806
    ink, step = inks.ink, (H - _TOP - 4) / len(rooms)
    above = (
        W < 360 and step >= 42
    )  # where the screen is narrow, the name goes above the scale when rows allow it
    size = 26 if above else min(34, int(step * 0.78))
    now = [said[room.source] for room in rooms if room.source in said]
    low, high, tick = _axis(now, fahrenheit)
    font = t._font(size)
    half_number = max(draw.textlength(_degrees(value), font=font) for value in [*now, 22.5]) / 2 + 5
    names_end = 118 if W >= 360 else 92
    # The ends of the scale leave room for a whole number: it never touches a name or the edge of the screen.
    left, right = (8 if above else names_end + 4) + half_number, W - 5 - half_number

    def at(value: float) -> float:
        return left + (min(max(value, low), high) - low) / (high - low) * (right - left)

    while (at(low + tick) - at(low)) < 32:
        tick *= 2
    _put(draw, outside, (10, 2, names_end, _TOP - 6), 17, ink, 10, **_MIDDLE)
    for value in range(low + -low % tick, high + 1, tick):
        x = at(value)
        if x - 16 < names_end:
            continue
        _put(draw, f"{value}°", (x - 20, 2, x + 20, _TOP - 6), 14, ink, **_CENTRE)
        for y in range(_TOP, H - 4, 4):
            draw.rectangle((int(x), y, int(x), y), fill=ink)
    names = 15 if above else _names_size(draw, rooms, names_end - 10, min(18, int(step * 0.8)))
    half = min(12.5, (step - 20) / 2) if above else min(step / 2 - 2.5, 22)
    spare = max(0, step - 20 - 2 * half) / 2 if above else 0
    for index, room in enumerate(rooms):
        top = _TOP + index * step
        if index == 0 or rooms[index - 1].floor != room.floor:
            draw.line((0, int(top), W, int(top)), fill=ink, width=2)
        y = top + spare + 18 + half if above else top + step / 2
        if above:
            _put(draw, room.name, (8, top + spare, W - 8, top + spare + 16), names, ink, **_MIDDLE)
        else:
            _put(draw, room.name, (10, top - 2, names_end, top + step - 2), names, ink, **_MIDDLE)
        value = said.get(room.source)
        if value is None:
            x = left - half_number
            text = word("no reading")
            width = draw.textlength(text, font=t._font(min(16, names))) + 12
            draw.rectangle((int(x), int(y - half + 1), int(x + width), int(y + half - 1)), fill=inks.paper)
            _put(draw, text, (x + 6, y - half - 2, W - 8, y + half - 2), min(16, names), ink, **_MIDDLE)
            continue
        state = _state(room, value)
        if room.low is not None or room.high is not None:
            zone = (at(low if room.low is None else room.low), at(high if room.high is None else room.high))
            draw.rectangle((int(zone[0]), int(y - half), int(zone[1]), int(y + half)), fill=inks.zone)
        else:
            zone = None
        x = at(value)
        box = (x - half_number, y - half, x + half_number, y + half)
        number_ink = ink
        if state != "fine":
            number_ink = inks.tag(draw, box, state)
        elif zone and inks.on_zone != ink:
            # Near the end of its zone a number is half on it and half beside it, so both need the same ink.
            draw.rectangle(tuple(int(v) for v in box), fill=inks.zone)
            number_ink = inks.on_zone
        lift = (
            size * 0.1
        )  # digits have nothing below the line, so their middle is higher than that of letters
        number = (x - half_number, y - half - lift, x + half_number, y + half - lift)
        _put(draw, _degrees(value), number, size, number_ink, **_CENTRE)


def _list(draw, rooms: list[Room], said: dict, outside: str, inks: _Inks) -> None:
    """Part of a screen: the names with their numbers, in two columns where that fits."""
    W, H = t._dims()  # noqa: N806
    ink, columns = inks.ink, 2 if W >= 280 else 1
    name, _, degrees = outside.rpartition(" ") if "°" in outside or "–" in outside else (outside, "", "")
    cells = [(name, degrees, "fine")]
    for room in rooms:
        value = said.get(room.source)
        cells.append((room.name, _degrees(value), "fine" if value is None else _state(room, value)))
    per_column = -(-len(cells) // columns)
    step, width = (H - 4) / per_column, W / columns
    size = min(22, int(step * 0.78))
    number = max(draw.textlength(cell[1], font=t._font(size)) for cell in cells) + 10
    names = _names_size(draw, rooms, width - number - 20, min(17, int(step * 0.75)))
    for index, (name, degrees, state) in enumerate(cells):
        x, y = index // per_column * width, 2 + index % per_column * step
        _put(draw, name, (x + 8, y - 1, x + width - number - 10, y + step - 1), names, ink, **_MIDDLE)
        box = (x + width - number - 5, y + 1, x + width - 5, y + step - 1)
        number_ink = ink if state == "fine" else inks.tag(draw, box, state)
        lift = size * 0.1
        _put(draw, degrees, (box[0], box[1] - lift, box[2], box[3] - lift), size, number_ink, **_CENTRE)
    if columns == 2:
        draw.line((int(W / 2), 4, int(W / 2), H - 4), fill=ink, width=1)
    elif degrees:
        draw.line((0, int(2 + step), W, int(2 + step)), fill=ink, width=1)
