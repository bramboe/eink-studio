"""The temperature of every room: which sensor tells it, what is comfortable there, and what it says now.

An item keeps its rooms as text, one line per room from the top of the house to the bottom:
"sensor.living|Living room|Ground floor|19|22" (source, name, floor, comfortable from, comfortable to).
What the sensors say is kept apart, "sensor.living 21.5", so a name or a comfort zone can change without asking again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from math import isfinite

MOST = 12  # more rows than this cannot be read on a 4.2-inch panel
CELSIUS, FAHRENHEIT = "°C", "°F"

# What is comfortable, in °C, by the kind of room its name tells (English, Dutch or German). The rooms people
# live in come first: with too many rooms, the last kinds are left out.
_LIVING = r"living|lounge|dining|study|office|woon|eetkamer|studeer|werk|kantoor|wohn|esszimmer|büro"
_PASSAGE = (
    r"\bhal|corridor|landing|\bentr|stairs|toilet|\bwc\b|utility|laundry|gang\b|overloop|bijkeuken|\btrap"
    r"|was(?:kamer|hok|ruimte)|flur|diele|waschk"
)
_STORAGE = r"attic|loft|storage|basement|cellar|zolder|vliering|berging|kelder|dachboden|keller"
_SHED = r"garage|shed|schuur|meterkast|techni"
_KINDS = tuple(
    (re.compile(words, re.IGNORECASE), low, high)
    for words, low, high in (
        (_LIVING, 19, 22),
        (r"kid|child|nurser|baby|kinder", 17, 20),
        (r"bed|guest|slaap|logeer|schlaf|gäste", 16, 19),
        (r"bath|shower|\bbad|douche|dusche", 20, 24),
        (r"kitchen|(?<!bij)keuken|küche", 18, 22),
        (r"(?!)", 18, 22),  # every other room
        (_PASSAGE, 15, 21),
        (_STORAGE, 14, 24),
        (_SHED, 5, 26),
    )
)
_OTHER = 5
_OUTSIDE = re.compile(
    r"outdoor|outside|garden(?! ?room)|balcon|patio|porch|yard|terras|buiten|tuin\b|balkon|garten\b|au(?:ß|ss)en",
    re.IGNORECASE,
)
_INSIDE = re.compile(r"indoor|inside|binnen|innen", re.IGNORECASE)
# Things that are in a room and tell a temperature, but not that of the room.
_NOT_A_ROOM = re.compile(
    r"\bdoor|window|water|leak|kettle|device.temp|internal|chip|\bcpu\b|processor|printer|router|\bnas\b|server"
    r"|\bdisk|battery|fridge|freezer|\boven\b|dryer|washer|boiler|radiator|\bflow\b|heating|target|setpoint"
    r"|inverter|dew.?point|feels|forecast|deur|raam|\blek|koelkast|vriezer|wasmachine|droger|omvormer|\baccu\b"
    r"|aanvoer|retour|dauwpunt|gevoels|verwacht",
    re.IGNORECASE,
)
_LEVELS = (
    (re.compile(r"attic|loft|zolder|vliering|dach|\btop\b", re.IGNORECASE), 90),
    (re.compile(r"basement|cellar|kelder|keller|souterrain", re.IGNORECASE), -1),
    (re.compile(r"ground|downstairs|begane|beneden|parterre|erdgeschoss|\beg\b", re.IGNORECASE), 0),
    (re.compile(r"third|derde|dritte", re.IGNORECASE), 3),
    (re.compile(r"second|tweede|zweite", re.IGNORECASE), 2),
    (re.compile(r"first|upstairs|eerste|boven|erste|obergeschoss", re.IGNORECASE), 1),
)


@dataclass(frozen=True)
class Room:
    source: str
    name: str
    floor: str = ""
    low: float | None = None
    high: float | None = None


def _number(text) -> float | None:
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        return None
    return value if isfinite(value) else None


def _plain(text, limit: int = 40) -> str:
    """A name on one line, without the mark that keeps the parts of a line apart."""
    return " ".join(str(text or "").replace("|", " ").split())[:limit].strip()


def read_rooms(text) -> list[Room]:
    """The rooms of an item. A line without a name is skipped; a comfort zone may be open or left out."""
    found = []
    for line in str(text or "").splitlines():
        source, name, floor, low, high = ([part.strip() for part in line.split("|")] + [""] * 5)[:5]
        low, high = _number(low), _number(high)
        if low is not None and high is not None and low > high:
            low, high = high, low
        if source and name:
            found.append(Room(source, name, floor, low, high))
    return found[:MOST]


def rooms_text(rooms: list[Room]) -> str:
    def degrees(value: float | None) -> str:
        return "" if value is None else f"{value:g}"

    return "\n".join(
        "|".join((room.source, _plain(room.name), _plain(room.floor), degrees(room.low), degrees(room.high)))
        for room in rooms
    )


def read_readings(text) -> dict[str, float]:
    """What the sources said last, as the item keeps it."""
    pairs = (line.rsplit(" ", 1) for line in str(text or "").splitlines() if " " in line)
    return {source: value for source, said in pairs if (value := _number(said)) is not None}


# ---------- what Home Assistant says ----------
def temperature(state, unit: str) -> float | None:
    """The temperature in this state, in `unit`: of a sensor, a thermostat or a weather service."""
    if not isinstance(state, dict):
        return None
    attrs, domain = state.get("attributes") or {}, str(state.get("entity_id", "")).split(".")[0]
    if domain == "sensor":
        value, own = _number(state.get("state")), attrs.get("unit_of_measurement")
        if own not in (CELSIUS, FAHRENHEIT):
            return None
    else:
        key = {"climate": "current_temperature", "weather": "temperature"}.get(domain)
        value, own = _number(attrs.get(key)) if key else None, attrs.get("temperature_unit") or unit
    if value is None or own == unit:
        return value
    return value * 9 / 5 + 32 if unit == FAHRENHEIT else (value - 32) * 5 / 9


def _settled(value: float, before: float | None, step: float) -> float:
    """Rounded to `step`. A value that hovers between two keeps the one it had, because every change costs the
    frame a refresh."""
    if before is not None and abs(value - before) <= step * 0.7:
        return before
    return round(value / step) * step


def readings_text(rooms: list[Room], outdoor: str, states: dict[str, dict], before, unit: str) -> str:
    """What the sources say now: rooms to half a degree, outside (and °F) to a whole one. A source that has no
    temperature now has no line."""
    had, lines = read_readings(before), {}
    for source in [*(room.source for room in rooms), *([outdoor] if outdoor else [])]:
        value = temperature(states.get(source), unit)
        if value is not None:
            step = 1 if source == outdoor or unit == FAHRENHEIT else 0.5
            lines[source] = f"{source} {_settled(value, had.get(source), step):g}"
    return "\n".join(lines.values())


# ---------- a first proposal ----------
def _kind(name: str) -> int:
    return next((index for index, kind in enumerate(_KINDS) if kind[0].search(name)), _OTHER)


def comfort(name: str, unit: str = CELSIUS) -> tuple[float, float]:
    """From where to where it is comfortable in a room with this name."""
    _, low, high = _KINDS[_kind(name)]
    return (round(low * 9 / 5 + 32), round(high * 9 / 5 + 32)) if unit == FAHRENHEIT else (low, high)


def _level(room: Room) -> float:
    """How high this room is in the house. Home Assistant does not pass on the level of a floor, so its name tells;
    without floors the kind of room does."""
    for words, level in _LEVELS:
        if words.search(room.floor or room.name):
            return level
    if found := re.search(r"-?\d+", room.floor):
        return int(found[0])
    return 0 if room.floor else 1 if _kind(room.name) in (1, 2, 3) else 0


def candidates(states: list[dict], places: dict[str, tuple[str, str]], unit: str) -> list[dict]:
    """Everything that tells a temperature, as a choice for a room. `places` has the area and floor per source.
    The ones that most likely tell the temperature of a room come first."""
    found = []
    for state in states:
        source = str(state.get("entity_id", "")) if isinstance(state, dict) else ""
        attrs = (state.get("attributes") or {}) if source else {}
        sensor = source.startswith("sensor.") and attrs.get("device_class") == "temperature"
        if not sensor and not (source.startswith("climate.") and "current_temperature" in attrs):
            continue
        name = _plain(attrs.get("friendly_name") or source, 80)
        area, floor = places.get(source, ("", ""))
        short = re.sub(
            r"[\s_-]*\b(?:temperatur(?:e|en)?|temperatuur)\b[\s_-]*", " ", name, flags=re.IGNORECASE
        )
        room = _plain(area or short) or _plain(name)
        low, high = comfort(room, unit)
        value = temperature(state, unit)
        # Without the area in it: "Laundry washer" is not the temperature of a room, "Washer room temperature" is.
        own = re.sub(
            re.escape(area) or "(?!)", " ", f"{name} {source.replace('_', ' ')}", flags=re.IGNORECASE
        )
        outside = bool(_OUTSIDE.search(f"{area} {own}")) and not _INSIDE.search(own)
        found.append(
            {
                "entity_id": source,
                "name": name,
                "area": _plain(area),
                "floor": _plain(floor),
                "room": room,
                "low": low,
                "high": high,
                "value": "—" if value is None else f"{value:.1f}".removesuffix(".0"),
                "unit": "" if value is None else unit,
                "outside": outside,
                "likely": bool(area) and not outside and not _NOT_A_ROOM.search(own),
            }
        )
    found.sort(
        key=lambda c: (not c["likely"], c["value"] == "—", c["entity_id"][:7] != "sensor.", c["name"].lower())
    )
    return found


def propose(found: list[dict]) -> list[Room]:
    """One source for every area with a temperature, from the top of the house to the bottom."""
    rooms: dict[str, Room] = {}
    for choice in found:
        if choice["likely"] and choice["area"] not in rooms:
            keys = ("entity_id", "room", "floor", "low", "high")
            rooms[choice["area"]] = Room(*(choice[key] for key in keys))
    kept = sorted(rooms.values(), key=lambda room: (_kind(room.name), room.name.lower()))[:MOST]
    return sorted(kept, key=lambda room: (-_level(room), room.floor.lower(), room.name.lower()))


def outdoor_choices(states: list[dict], found: list[dict], unit: str) -> list[dict]:
    """What can tell the temperature outside: a sensor in the garden first, then a weather service, then the rest."""
    weather = []
    for state in states:
        source = str(state.get("entity_id", "")) if isinstance(state, dict) else ""
        if source.startswith("weather."):
            value = temperature(state, unit)
            weather.append(
                {
                    "entity_id": source,
                    "name": _plain((state.get("attributes") or {}).get("friendly_name") or source, 80),
                    "area": "",
                    "value": "—" if value is None else f"{value:.1f}".removesuffix(".0"),
                    "unit": "" if value is None else unit,
                }
            )
    sensors = [choice for choice in found if choice["entity_id"].startswith("sensor.")]
    there = [choice for choice in sensors if choice["outside"] and choice["value"] != "—"]
    return there + weather + [choice for choice in sensors if choice not in there]
