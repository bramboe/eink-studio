"""Items about days: counting down, birthdays, waste collection and the electricity prices of a day."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone

from . import templates as t
from .words import day_month, weekday, word

_MIDDLE = {"valign": "middle"}
_CENTRE = {"align": "center", "valign": "middle"}
_MONTHS = ("jan", "feb", "mar mrt maa mär", "apr", "may mei mai", "jun", "jul", "aug", "sep", "oct okt")
_MONTHS += (
    "nov",
    "dec dez",
)
_WRITTEN = (
    re.compile(r"(?<!\d)(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})(?!\d)"),
    re.compile(r"(?<!\d)(?P<d>\d{1,2})[-/.](?P<m>\d{1,2})(?:[-/.](?P<y>\d{4}))?(?!\d)"),
    re.compile(r"(?<!\d)(?P<d>\d{1,2})\s+(?P<m>[^\W\d_]{3,})\.?(?:\s+(?P<y>\d{4}))?(?!\d)"),
)


def _month(text: str) -> int | None:
    if text.isdigit():
        return int(text)
    start = text[:3].lower()
    return next((index for index, names in enumerate(_MONTHS, 1) if start in names.split()), None)


def read_line(line: str) -> tuple[str, int | None, int, int] | None:
    """A line such as "Emma 12-03-2019", "12 maart Emma" or "2026-01-05 Paper": what, year, month and day.
    The day comes before the month. None: there is no date in it."""
    for pattern in _WRITTEN:
        for found in pattern.finditer(line):
            month, day = _month(found["m"]), int(found["d"])
            year = int(found["y"]) if found["y"] else None
            try:
                date(year or 2000, month or 0, day)
            except ValueError:
                continue
            what = f"{line[: found.start()]} {line[found.end() :]}"
            return " ".join(re.sub(r"\(\s*\)", " ", what).split()).strip(" ,;:–—|·-"), year, month, day
    return None


def _on(year: int, month: int, day: int) -> date:
    """29 February is on the 28th in other years."""
    return date(year, month, day if (month, day) != (2, 29) or _leap(year) else 28)


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def next_time(month: int, day: int, today: date) -> date:
    this_year = _on(today.year, month, day)
    return this_year if this_year >= today else _on(today.year + 1, month, day)


def _when(day: date, today: date) -> str:
    left = (day - today).days
    return word("Today") if left == 0 else word("Tomorrow") if left == 1 else word("In {} days", left)


def _full(day: date) -> str:
    return f"{weekday(day.weekday())} {day_month(day)}"


def _lines(values: dict, key: str) -> list[str]:
    return [line.strip() for line in str(values.get(key) or "").splitlines() if line.strip()]


def _put(draw, text, box, size: int, fill, least: int = 11, **how) -> int:
    return t._fit(draw, text, tuple(int(v) for v in box), size=size, min_size=least, fill=fill, **how)


def draw_countdown(draw, values: dict, ink, paper) -> None:
    W, H = t._dims()
    title, written = t._safe(values.get("title"), 80), read_line(str(values.get("until") or ""))
    today = date.today()
    low = H < t._LOW
    top, bottom = (30, 26) if low else (62, 56)
    _put(draw, title, (14, 6, W - 14, top), 20 if low else 30, ink, **_CENTRE)
    if not written:
        _put(draw, word("Choose a date"), (14, top, W - 14, H - 10), 24, ink, **_CENTRE)
        return
    _, year, month, day = written
    goal = date(year, month, day) if year else next_time(month, day, today)
    left = (goal - today).days
    number = t._colour(values.get("number_colour"), t._RED)
    number = ink if number == paper else number
    if left == 0:
        _put(draw, word("Today!"), (14, top, W - 14, H - (22 if low else 36)), 110, number, 24, **_CENTRE)
    else:
        nights = values.get("count", "nights") == "nights"
        if left < 0:
            what = "day ago" if left == -1 else "days ago"
        elif nights:
            what = "more night" if left == 1 else "more nights"
        else:
            what = "more day" if left == 1 else "more days"
        _put(
            draw,
            str(abs(left)),
            (14, top, W - 14, H - bottom - (18 if low else 30)),
            170,
            number,
            30,
            **_CENTRE,
        )
        box = (14, H - bottom - (22 if low else 32), W - 14, H - (22 if low else 38))
        _put(draw, word(what), box, 18 if low else 26, ink, **_CENTRE)
    _put(
        draw,
        _full(goal),
        (14, H - (20 if low else 32), W - 14, H - (2 if low else 8)),
        14 if low else 18,
        ink,
        **_CENTRE,
    )


def draw_birthdays(draw, values: dict, ink, paper, header, header_ink) -> None:
    W, H = t._dims()
    bar, today = t._bar(), date.today()
    draw.rectangle((0, 0, W, bar), fill=header)
    t._header(draw, word(values.get("title") or "Birthdays"), fill=header_ink)
    people = []
    for line in _lines(values, "people"):
        found = read_line(line)
        if found is None:
            people.append((date.max, line, None))  # the date is missing: show it, so it can be mended
            continue
        name, year, month, day = found
        next_one = next_time(month, day, today)
        age = next_one.year - year if year and year < next_one.year else None
        people.append((next_one, name, age))
    people.sort(key=lambda person: person[0])
    if not people:
        _put(draw, word("No birthdays yet"), (18, bar + 14, W - 18, bar + 44), 20, ink)
        return
    row = 48 if H >= t._LOW else 38
    light = t._colour(values.get("highlight_colour"), t._YELLOW)
    for index, (day, name, age) in enumerate(people[: max(1, (H - bar - 4) // row)]):
        y = bar + 4 + index * row
        fill, now = ink, day == today
        if now and light != paper:
            draw.rectangle((0, y, W, y + row - 2), fill=light)
            fill = t._text_on(light)
        if day == date.max:
            what, when = name, word("Add a date")
        else:
            what = word("{} turns {}" if not now else "{} is {} today!", name, age) if age else name
            when = _full(day) if now else f"{_when(day, today)} · {_full(day)}"
        _put(draw, what, (18, y + 3, W - 14, y + row // 2 + 3), 20, fill, 13, **_MIDDLE)
        _put(draw, when, (18, y + row // 2 + 2, W - 14, y + row - 4), 14, fill, **_MIDDLE)


# What waste is called, in English, Dutch and German, and the ink its bin is drawn in.
_WASTE = (
    (t._YELLOW, "pmd plastic pbd recycl verpakking verpackung gelb packag"),
    (t._WHITE, "papier paper karton cardboard oud-papier"),
    (t._RED, "gft gf+e bio groen tuin organic garden food compost gemüse"),
    (t._BLACK, "rest grijs residual refuse general rubbish garbage trash müll hausmüll"),
    (t._WHITE, "glas glass textiel textile grof bulky kerstb christmas chemisch hazard afval waste"),
)


def waste_ink(name: str) -> tuple[int, int, int] | None:
    """The ink for a bin with this waste. None: this does not look like waste."""
    low = name.lower()
    return next((ink for ink, words in _WASTE if any(part in low for part in words.split())), None)


def _bin(draw, x: float, y: float, s: float, fill, ink, paper) -> None:
    """A wheelie bin, s high, in the ink of what goes in it."""
    w, line = s * 0.62, max(2, int(s / 22))
    body = [(x + s * 0.04, y + s * 0.24), (x + w - s * 0.04, y + s * 0.24)]
    body += [(x + w - s * 0.1, y + s * 0.88), (x + s * 0.1, y + s * 0.88)]
    draw.polygon(body, fill=fill)
    for start, end in zip(body, body[1:] + body[:1]):
        draw.line((*start, *end), fill=ink, width=line)
    draw.rectangle((x, y + s * 0.13, x + w, y + s * 0.24), fill=fill, outline=ink, width=line)
    draw.rectangle(
        (x + w * 0.35, y + s * 0.05, x + w * 0.65, y + s * 0.13), fill=paper, outline=ink, width=line
    )
    wheel = s * 0.1
    draw.ellipse(
        (x + w - s * 0.28, y + s * 0.8, x + w - s * 0.28 + 2 * wheel, y + s),
        fill=paper,
        outline=ink,
        width=line,
    )


def collections(text: str, today: date) -> list[tuple[date, list[str]]]:
    """The days to come with what is collected, from lines with a date."""
    days: dict[date, list[str]] = {}
    for line in str(text or "").splitlines():
        found = read_line(line)
        if not found:
            continue
        name, year, month, day = found
        moment = date(year, month, day) if year else next_time(month, day, today)
        if moment >= today and name not in days.setdefault(moment, []):
            days[moment].append(name)
    return sorted(days.items())


def draw_waste(draw, values: dict, ink, paper, header, header_ink) -> None:
    W, H = t._dims()
    bar, today = t._bar(), date.today()
    low, narrow = H < t._LOW, W < 280
    days = collections(values.get("events"), today)
    evening = bool(days) and (days[0][0] - today).days == 1
    draw.rectangle((0, 0, W, bar), fill=header)
    title = word("Put it out tonight") if evening else word(values.get("title") or "Waste")
    t._header(draw, title, fill=header_ink)
    if not days:
        _put(draw, word("Nothing to put out"), (18, bar + 14, W - 18, bar + 44), 20, ink)
        return
    (day, names), later = days[0], days[1:]
    icon = 54 if low or narrow else 96
    top, shown = bar + 10, names[: 2 if low or narrow else 3]
    for index, name in enumerate(shown):
        _bin(draw, 18 + index * icon * 0.72, top, icon, waste_ink(name) or t._WHITE, ink, paper)
    text_x = 18 + len(shown) * icon * 0.72 + 6
    if narrow:
        text_x, first = 18, (top + icon + 6, top + icon + 32, top + icon + 78)
    else:
        first = (top + 2, top + icon * 0.4, top + icon)
    _put(draw, _when(day, today), (text_x, first[0], W - 12, first[1]), 28, ink, 15, **_MIDDLE)
    _put(draw, ", ".join(names), (text_x, first[1] + 2, W - 12, first[2]), 21, ink, 12, max_lines=2)
    y = first[2] + 12
    if not low and later and y < H - 24:
        draw.line((18, y - 4, W - 18, y - 4), fill=ink, width=1)
    for day, names in later:
        if y + 24 > H - 2:
            break
        text = f"{_full(day)}  {', '.join(names)}"
        _put(draw, text, (18, y, W - 14, y + 22), 17, ink, 12, **_MIDDLE)
        y += 26


def _price(value: float, currency: str) -> str:
    amount = f"{abs(value):.2f}"
    amount = amount.replace(".", ",") if word("Today") == "Vandaag" else amount
    return f"{'-' if value < 0 and float(f'{abs(value):.2f}') else ''}{currency}{amount}"


def _clock(day: date | None, minutes: int) -> str:
    """The time so many minutes after midnight, also on a day that the clock changes."""
    midnight = datetime.combine(day or date.today(), time()).astimezone()
    return (midnight.astimezone(timezone.utc) + timedelta(minutes=minutes)).astimezone().strftime("%H:%M")


def cheapest(prices: list[float], count: int) -> int:
    """Where the cheapest `count` steps in a row begin."""
    return min(range(len(prices) - count + 1), key=lambda start: sum(prices[start : start + count]))


def draw_prices(draw, values: dict, ink, paper, header, header_ink) -> None:
    W, H = t._dims()
    bar, low = t._bar(), H < t._LOW
    prices = [float(value) for value in str(values.get("prices") or "").split()]
    draw.rectangle((0, 0, W, bar), fill=header)
    title = word(values.get("title") or "Electricity")
    try:
        day = date.fromisoformat(str(values.get("day")))
    except ValueError:
        day = None
    when = "" if day is None else word("Tomorrow") if day == date.today() + timedelta(days=1) else _full(day)
    t._header(draw, " · ".join(part for part in (title, when) if part), fill=header_ink)
    if len(prices) < 2:
        _put(draw, word("No prices yet"), (18, bar + 14, W - 18, bar + 44), 20, ink)
        return
    step = (
        max(1, round(24 * 60 / len(prices) / 15)) * 15
    )  # minutes: 15, 30 or 60, also on a day of 23 or 25 hours
    count = min(len(prices), max(1, int(values.get("cheap_hours") or 3) * 60 // step))
    start, high = cheapest(prices, count), max(range(len(prices)), key=prices.__getitem__)
    currency = str(values.get("currency") or "€")

    def say(text: str, what: str) -> str:
        return what if W < 280 else word(text, what)  # half a screen has no room for the word

    good = f"{_clock(day, start * step)}–{_clock(day, (start + count) * step)}"
    average = _price(sum(prices[start : start + count]) / count, currency)
    lines = [(t._colour(values.get("cheap_colour"), t._YELLOW), say("Cheapest {}", f"{good} · {average}"))]
    if not low:
        peak = f"{_clock(day, high * step)} · {_price(prices[high], currency)}"
        lines.append((t._colour(values.get("dear_colour"), t._RED), say("Highest {}", peak)))
    row = 25
    text_top = H - 6 - row * len(lines)
    for index, (colour, text) in enumerate(lines):
        y = text_top + index * row
        draw.rectangle((16, y + 5, 30, y + 19), fill=colour, outline=ink, width=1)
        _put(draw, text, (38, y, W - 10, y + row - 1), 18, ink, 11, **_MIDDLE)
    # The day in bars, with the hours below.
    left, right, top, base = 16, W - 16, bar + 10, text_top - (18 if low else 24)
    most, least = max(*prices, 0), min(*prices, 0)
    scale = (base - top) / ((most - least) or 1)
    zero = base + least * scale
    width = (right - left) / len(prices)
    gap = 1 if width >= 4 else 0
    for index, price in enumerate(prices):
        colour = lines[0][0] if start <= index < start + count else ink
        if index == high and len(lines) > 1:
            colour = lines[1][0]
        x0, x1 = left + index * width, left + (index + 1) * width - gap
        y0, y1 = sorted((zero - price * scale, zero))
        box = (int(x0), int(min(y0, zero - 1)), max(int(x0), int(x1) - 1), int(y1))
        draw.rectangle(box, fill=colour)
        if colour != ink and width >= 6:
            draw.rectangle(box, outline=ink, width=1)
    if any(price < 0 for price in prices):
        draw.line((left, zero, right, zero), fill=ink, width=1)
    for hour in (0, 6, 12, 18, 24):
        x = left + hour / 24 * (right - left)
        box = (x - 16, base + 2, x + 16, base + 18)
        align = "left" if hour == 0 else "right" if hour == 24 else "center"
        box = (left, *box[1:]) if hour == 0 else (*box[:2], right, box[3]) if hour == 24 else box
        _put(draw, str(hour), box, 13, ink, align=align)
