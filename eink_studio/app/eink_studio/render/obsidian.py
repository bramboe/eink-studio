"""The four layouts of an Obsidian item: a week, today, a list and a page."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from . import templates as t
from .dishes import draw_dish
from .words import chosen_language, word

# The words the layouts add to a note, in the language the note asks for, else the one chosen in Settings.
_WORDS = {
    "en": {
        "days": "MON TUE WED THU FRI SAT SUN",
        "months": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
        "week": "week",
        "tomorrow": "Tomorrow",
        "start": "Start at",
        "more": "more",
        "nothing": "Nothing planned",
        "missing": "No note yet",
        "empty": "Nothing here",
    },
    "nl": {
        "days": "MA DI WO DO VR ZA ZO",
        "months": "jan feb mrt apr mei jun jul aug sep okt nov dec",
        "week": "week",
        "tomorrow": "Morgen",
        "start": "Begin om",
        "more": "meer",
        "nothing": "Niets gepland",
        "missing": "Nog geen notitie",
        "empty": "Niets te tonen",
    },
    "de": {
        "days": "MO DI MI DO FR SA SO",
        "months": "Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez",
        "week": "Woche",
        "tomorrow": "Morgen",
        "start": "Beginn um",
        "more": "weitere",
        "nothing": "Nichts geplant",
        "missing": "Noch keine Notiz",
        "empty": "Nichts zu zeigen",
    },
}


def _content(values: dict) -> dict:
    try:
        content = json.loads(values.get("content") or "{}")
    except (TypeError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


def _pairs(value: Any, count: int) -> list[list[str]]:
    rows = [[str(part or "") for part in row[:2]] for row in value or [] if isinstance(row, list)]
    rows = [(row + ["", ""])[:2] for row in rows][:count]
    return rows + [["", ""]] * (count - len(rows))


def _language(values: dict) -> str:
    asked = values.get("language") or chosen_language()
    return asked if asked in _WORDS else "en"


def draw_note(draw, values: dict[str, Any], ink, header, header_ink) -> None:
    width, height = t._dims()
    content, layout = _content(values), values.get("layout")
    words = _WORDS[_language(values)]
    bar, now = t._bar(), datetime.now().date()
    try:
        day = date.fromisoformat(str(content.get("date")))
    except ValueError:
        day = now
    if isinstance(content.get("poster"), dict):
        _poster(draw, content, values, words, header, header_ink)
        return
    draw.rectangle((0, 0, width, bar), fill=header)
    title = str(values.get("title") or "Obsidian")
    if layout == "week":
        title = f"{title} · {words['week']} {day.isocalendar().week}"
    elif layout == "today":
        name, month = words["days"].split()[day.weekday()], words["months"].split()[day.month - 1]
        title = f"{title} · {name.capitalize() if words is _WORDS['en'] else name.lower()} {day.day} {month}"
    t._header(draw, title, fill=header_ink)
    if not content or "missing" in content:
        t._fit(
            draw,
            f"{words['missing']}: {content['missing']}" if content else word("Choose a screen note"),
            (18, bar + 8, width - 18, height - 10),
            size=22,
            min_size=13,
            max_lines=4,
            align="center",
            valign="middle",
            fill=ink,
        )
    elif layout == "week":
        today = now.weekday() if now.isocalendar()[:2] == day.isocalendar()[:2] else None
        _week(draw, _pairs(content.get("days"), 7), today, values, words, ink, bar)
    elif layout == "today":
        _today(draw, content, words, ink, bar)
    else:
        blocks = content.get("blocks") if layout == "note" else content.get("items")
        _page(draw, blocks or [], int(content.get("left") or 0), words, ink, bar)


def _week(draw, days: list[list[str]], today: int | None, values: dict, words: dict, ink, bar: int) -> None:
    width, height = t._dims()
    highlight = t._colour(values.get("highlight_colour"), t._YELLOW)
    # A low layout shows the days that fit, from today on.
    count = min(7, max(1, (height - bar - 2) // 24))
    first = min(today or 0, 7 - count)
    row = (height - bar - 2) // count
    wide = width >= 280
    left, right = (64 if wide else 50), width - (10 if wide else 6)
    for index in range(first, first + count):
        what, detail = days[index]
        y = bar + 2 + (index - first) * row
        row_ink = ink
        if index == today:
            draw.rectangle((0, y, width, y + row - 1), fill=highlight)
            row_ink = t._text_on(highlight)
        t._fit(
            draw,
            words["days"].split()[index],
            (12 if wide else 6, y, left - 4, y + row),
            size=16,
            min_size=10,
            fill=row_ink,
            valign="middle",
        )
        # The detail stands under the dish, when the dish leaves room for it.
        below = 13 if detail and row >= 30 else 0
        if below and draw.textlength(what, font=t._font(t._scaled(14))) > (right - left) * (
            1 if row < 44 else 2
        ):
            below = 0
        t._fit(
            draw,
            what or "—",
            (left, y + 1, right, y + row - 1 - below),
            size=18,
            single_min=14,
            wrap_size=14,
            min_size=11,
            max_lines=2,
            valign="middle",
            spacing=1.08,
            fill=row_ink,
        )
        if below:
            t._fit(
                draw,
                detail,
                (left, y + row - 2 - below, right, y + row - 1),
                size=12,
                min_size=11,
                fill=row_ink,
            )


def _today(draw, content: dict, words: dict, ink, bar: int) -> None:
    width, height = t._dims()
    (what, detail), (tomorrow, _) = _pairs([content.get("today"), content.get("next")], 2)
    items = [str(item) for item in content.get("items") or []]
    side = 16 if width >= 280 else 8
    bottom = height - 6
    if tomorrow and height >= 180:
        bottom = height - 28
        draw.line((side, bottom, width - side, bottom), fill=ink, width=1)
        t._fit(
            draw,
            f"{words['tomorrow']}: {tomorrow}",
            (side, bottom + 3, width - side, height - 3),
            size=15,
            min_size=11,
            valign="middle",
            fill=ink,
        )
    room = bottom - bar
    dish_end = bar + (int(room * 0.4) if items else room - (30 if detail else 8))
    y = t._fit(
        draw,
        what or words["nothing"],
        (side, bar + 8, width - side, dish_end),
        size=30 if items else 40,
        min_size=14,
        max_lines=3,
        spacing=1.1,
        valign="top" if items else "middle",
        fill=ink,
    )
    if detail:
        box = (side, y + 1, width - side, y + 20) if items else (side, dish_end, width - side, dish_end + 24)
        t._fit(draw, detail, box, size=15, min_size=11, fill=ink)
        y = box[3]
    if items:
        box = (side, y + 6, width - side, bottom - 4)
        _columns(draw, items, int(content.get("left") or 0), box, words["more"], ink)


def _poster(draw, content: dict, values: dict, words: dict, band, band_ink) -> None:
    """Today's dish as a drawing of its kind, with its name in a band below it."""
    width, height = t._dims()
    poster, background = content["poster"], t._colour(values.get("highlight_colour"), t._YELLOW)
    what, detail = _pairs([content.get("today")], 1)[0]
    ink, side, wide = t._text_on(background), 14 if width >= 280 else 8, width >= 300
    top = height - max(40, round(height * 0.29))
    draw.rectangle((0, 0, width, height), fill=background)
    draw.rectangle((0, top, width, height), fill=band)

    title = str(values.get("title") or "Obsidian")
    end = t._fit(
        draw,
        title,
        (side, 5, width // 2 - 4 if wide else width - side, 37),
        size=28 if height >= t._LOW else 20,
        min_size=13,
        fill=ink,
    )
    # When to start, or how long it takes when the note does not say when dinner is; then the note for the day.
    minutes, start = poster.get("minutes"), poster.get("start")
    facts = [f"{words['start']} {start}" if start else f"{minutes} min" if minutes else "", detail]
    y = 11 if wide else end + 2
    for fact in filter(None, facts):
        box = (width // 2 + 4 if wide else side, y, width - side, y + 20)
        t._fit(draw, fact, box, size=16, min_size=11, fill=ink, align="right" if wide else "left")
        y += 20
    draw_dish(draw, poster.get("kind"), (0, y if detail or not wide else 0, width, top - 6), background)
    _name(draw, what or words["nothing"], (side, top + 6, width - side, height - 6), band_ink)


def _name(draw, text: str, box, ink) -> None:
    """The name as large as the band allows, measured by what is really drawn: no letter leaves the screen."""
    x0, y0, x1, y1 = box
    text = " ".join(t._safe(text).split())
    for size in range(72, 11, -1):
        font, step = t._font(size), round(size * 1.04)
        lines = t._wrap(draw, text, font, x1 - x0)
        boxes = [draw.textbbox((0, 0), line, font=font) for line in lines]
        upper, lower = boxes[0][1], step * (len(lines) - 1) + boxes[-1][3]
        if lower - upper <= y1 - y0 and all(b[2] - b[0] <= x1 - x0 for b in boxes):
            break
    else:
        room = max(1, (y1 - y0) // step)
        if len(lines) > room:
            lines = [*lines[: room - 1], " ".join(lines[room - 1 :])]
        lines = [t._ellipsize(draw, line, font, x1 - x0) for line in lines]
        boxes = [draw.textbbox((0, 0), line, font=font) for line in lines]
        upper, lower = boxes[0][1], step * (len(lines) - 1) + boxes[-1][3]
    y = y0 + (y1 - y0 - (lower - upper)) / 2 - upper
    for line, (left, _, right, _) in zip(lines, boxes, strict=True):
        t._put(draw, (round(x0 + (x1 - x0 - (right - left)) / 2 - left), round(y)), line, font, ink)
        y += step


def _columns(draw, items: list[str], left_out: int, box, more: str, ink) -> None:
    """Short lines in one or two columns; the last place says how many more there are."""
    x0, y0, x1, y1 = box
    count = 2 if x1 - x0 >= 300 else 1
    size = next(
        (s for s in (16, 15, 14, 13) if (y1 - y0) // (s + 5) * count >= len(items) + bool(left_out)), 13
    )
    line, column = size + 5, (x1 - x0 + 12) // count
    rows = max(1, (y1 - y0) // line)
    if len(items) + bool(left_out) > rows * count:
        kept = rows * count - 1
        left_out += len(items) - kept
        items = items[:kept]
    lines = items + ([f"+{left_out} {more}"] if left_out else [])
    for index, text in enumerate(lines):
        x, y = x0 + index // rows * column, y0 + index % rows * line
        last = left_out and index == len(lines) - 1
        if not last:
            draw.rectangle((x, y + size // 2 - 1, x + 3, y + size // 2 + 2), fill=ink)
            # Too long: what comes after a comma ("onion, finely chopped") goes first.
            while "," in text and draw.textlength(text, font=t._font(t._scaled(size))) > column - 22:
                text = text.rpartition(",")[0]
        t._fit(
            draw,
            text,
            (x if last else x + 10, y, x + column - 12, y + line),
            size=size,
            min_size=t._scaled(size),
            fill=ink,
        )


def _page(draw, blocks: list[dict], left_out: int, words: dict, ink, bar: int) -> None:
    """Headings, paragraphs, list lines and tasks below each other, in the largest type that shows it all."""
    width, height = t._dims()
    side = 18 if width >= 280 else 8
    top, bottom = bar + (12 if bar == 56 else 6), height - 6
    blocks = [block for block in blocks if isinstance(block, dict) and block.get("t")]
    if not blocks:
        t._text(draw, (side, top + 6), words["empty"], size=20, fill=ink)
        return

    def style(block: dict, size: int) -> dict:
        big = block.get("k") == "h"
        used = size + 3 if big else size
        return dict(size=used, single_min=used, wrap_size=used, min_size=min(used, 12), max_lines=8, fill=ink)

    def place(size: int) -> list[tuple[dict, int, int]]:
        placed, y = [], top
        for block in blocks:
            if placed and block.get("k") == "h":
                y += 6
            x = side if block.get("k") in ("h", "p") else side + size + 10
            end = t._fit(draw, block["t"], (x, y, width - side, y + 2000), measure=True, **style(block, size))
            placed.append((block, y, end))
            y = end + max(5, size // 2) + (5 if block.get("k") == "h" else 0)
        return placed

    placed, size = [], 18
    for size in (18, 16, 14, 13):
        placed = place(size)
        if placed[-1][2] <= bottom - (20 if left_out else 0):
            break
    else:
        # Not everything fits: the last line says how many are missing.
        fitting = [entry for entry in placed if entry[2] <= bottom - 20]
        left_out += len(placed) - len(fitting)
        placed = fitting
    for block, y, end in placed:
        x = side
        if block.get("k") not in ("h", "p"):
            x, done = side + size + 10, block.get("done")
            if done is None:
                middle = y + t._scaled(size) // 2 + 1
                draw.rectangle((side + 5, middle - 2, side + 9, middle + 2), fill=ink)
            else:
                draw.rectangle((side, y + 1, side + size, y + 1 + size), outline=ink, width=2)
                if done:
                    draw.rectangle((side + 4, y + 5, side + size - 4, y + size - 3), fill=ink)
        t._fit(draw, block["t"], (x, y, width - side, y + 2000), **style(block, size))
        if block.get("k") == "h":
            draw.line((side, end + 5, width - side, end + 5), fill=ink, width=1)
    if left_out:
        t._text(draw, (side, height - 22), f"+{left_out} {words['more']}", size=14, fill=ink)
