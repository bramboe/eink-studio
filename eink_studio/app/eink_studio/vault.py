"""Obsidian: read-only access to a vault in a folder of Home Assistant, and notes that describe a screen.

A screen note is an ordinary note with the property `eink`. Its properties say what the screen shows and how:

    eink: week                                      # week, today, list or note
    from: Recipes/Menus/{{year}}-W{{week}}*  # the note to read; left out: this note itself
    section: Meals                                  # only the part under this heading
    header: red

Nothing in the vault is ever written. Only notes inside the connected folder are read: hidden folders and
links that lead out of it are skipped.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from .storage import _read_json, write_json

ROOTS = (Path("/share"), Path("/media"))
MAX_NOTE = 1024 * 1024
MAX_NOTES = 20_000
MAX_ITEMS = 40  # more never fits on a screen
LAYOUTS = ("week", "today", "list", "note")
COLOURS = ("black", "white", "yellow", "red")

# property -> the value it sets on the item, and what it is when left out
_LOOK = {
    "header": ("header_colour", "black"),
    "header-text": ("header_text_colour", "auto"),
    "background": ("background_colour", "white"),
    "text": ("text_colour", "auto"),
    "highlight": ("highlight_colour", "yellow"),
}

_DAYS = (
    ("monday", "mon", "maandag", "ma", "montag", "mo"),
    ("tuesday", "tue", "dinsdag", "di", "dienstag"),
    ("wednesday", "wed", "woensdag", "wo", "mittwoch", "mi"),
    ("thursday", "thu", "donderdag", "do", "donnerstag"),
    ("friday", "fri", "vrijdag", "vr", "freitag", "fr"),
    ("saturday", "sat", "zaterdag", "za", "samstag", "sa"),
    ("sunday", "sun", "zondag", "zo", "sonntag", "so"),
)
_DAY_INDEX = {name: index for index, names in enumerate(_DAYS) for name in names}


class VaultError(Exception):
    """Something about the vault or a note that the user can act on."""


def _same(text: str) -> str:
    """For comparing names: macOS writes é as two characters, others as one."""
    return unicodedata.normalize("NFC", text).casefold().strip()


# ---------- the connected folder ----------
def roots() -> list[Path]:
    """Where a vault can be. Outside Home Assistant, EINK_STUDIO_VAULTS names the folder to look in."""
    own = os.environ.get("EINK_STUDIO_VAULTS")
    return [Path(own)] if own else [root for root in ROOTS if root.is_dir()]


def _notes_in(folder: Path) -> bool:
    try:
        return any(entry.name.endswith(".md") for entry in os.scandir(folder) if entry.is_file())
    except OSError:
        return False


def find_vaults() -> list[str]:
    """Folders that look like a vault: with Obsidian's own settings folder, or with notes in them.

    A copy can lack the settings folder; then the folder all of it is in is offered as well."""
    found = []

    def look(folder: Path, depth: int) -> None:
        if (folder / ".obsidian").is_dir() or _notes_in(folder):
            found.append(str(folder))
            return
        if depth == 0:
            return
        try:
            below = sorted(e.path for e in os.scandir(folder) if e.is_dir(follow_symlinks=False))
        except OSError:
            return
        for path in below:
            if not Path(path).name.startswith("."):
                look(Path(path), depth - 1)

    for root in roots():
        start = len(found)
        look(root, 3)
        for path in map(Path, found[start:]):
            top = root / path.relative_to(root).parts[0] if path != root else root
            if not (path / ".obsidian").is_dir() and str(top) not in found:
                found.append(str(top))
    return sorted(found, key=lambda path: (not (Path(path) / ".obsidian").is_dir(), path.count("/"), path))[
        :50
    ]


def connect(data_dir: Path, folder) -> Vault:
    """Remember this folder as the vault, when it is one of the places a vault can be."""
    if not isinstance(folder, str) or not folder.strip() or len(folder) > 1000:
        raise VaultError("Choose the folder of your vault")
    path = Path(folder.strip()).resolve()
    if not any(path == root.resolve() or root.resolve() in path.parents for root in roots()):
        raise VaultError("Choose a folder in the share or media folder of Home Assistant")
    if not path.is_dir():
        raise VaultError("This folder does not exist")
    vault = Vault(path)  # an empty folder is refused before it replaces the one that worked
    write_json(data_dir / "obsidian.json", {"folder": str(path)})
    return vault


def connected(data_dir: Path) -> str | None:
    config = _read_json(data_dir / "obsidian.json", None)
    return config.get("folder") if isinstance(config, dict) else None


def open_vault(data_dir: Path) -> Vault:
    folder = connected(data_dir)
    if not folder:
        raise VaultError("No Obsidian vault is connected")
    return Vault(Path(folder))


def disconnect(data_dir: Path) -> None:
    (data_dir / "obsidian.json").unlink(missing_ok=True)


# ---------- notes ----------
class Vault:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.paths = self._index()
        if not self.paths:  # such as a network folder that is not there now: keep what the screen shows
            raise VaultError("The Obsidian vault cannot be read or is empty")

    def _index(self) -> dict[str, str]:
        """Every note: its path without .md, ready to compare, and the path itself."""
        paths: dict[str, str] = {}
        for folder, below, files in os.walk(self.root):
            below[:] = sorted(name for name in below if not name.startswith("."))
            for name in files:
                if name.endswith(".md") and not name.startswith("."):
                    path = os.path.relpath(os.path.join(folder, name), self.root)
                    paths[_same(path[:-3])] = path
            if len(paths) > MAX_NOTES:
                raise VaultError("This vault has too many notes")
        return paths

    def read(self, path: str) -> str:
        target = (self.root / path).resolve()
        if self.root.resolve() not in target.parents:
            raise VaultError("This note is outside the vault")
        try:
            with target.open("rb") as stream:
                data = stream.read(MAX_NOTE + 1)
        except OSError as err:
            raise VaultError(f"The note “{Path(path).stem}” could not be read") from err
        if len(data) > MAX_NOTE:
            raise VaultError(f"The note “{Path(path).stem}” is too long")
        return data.decode("utf-8", "replace").replace("\r\n", "\n")

    def find(self, wanted: str) -> str | None:
        """The note with this path or name. `*` stands for anything; of several, the last by name."""
        wanted = _same(re.sub(r"\.md$", "", wanted.strip().strip("/")))
        if not wanted:
            return None
        if "*" not in wanted:
            if wanted in self.paths:
                return self.paths[wanted]
            hits = [key for key in self.paths if key.endswith("/" + wanted)]
            return self.paths[min(hits, key=lambda key: (key.count("/"), key))] if hits else None
        pattern = wanted.replace("[", "[[]").replace("?", "[?]")
        hits = [key for key in self.paths if fnmatch.fnmatchcase(key, pattern)]
        hits = hits or [key for key in self.paths if fnmatch.fnmatchcase(key, "*/" + pattern)]
        return self.paths[max(hits)] if hits else None

    def screens(self) -> list[dict]:
        """The notes that describe a screen."""
        found = []
        for path in self.paths.values():
            try:
                with (self.root / path).open("rb") as stream:
                    if stream.read(3) != b"---":
                        continue
                properties, _ = split_note(self.read(path))
            except (OSError, VaultError):
                continue
            if "eink" in properties:
                layout = _word(properties["eink"])
                found.append({"path": path, "title": _title(properties, path), "layout": layout})
        return sorted(found, key=lambda screen: screen["title"].casefold())


def _scalar(text: str) -> str:
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return re.sub(r"\s+#.*$", "", text)


def split_note(text: str) -> tuple[dict, str]:
    """A note's properties (each a text or a list of texts) and what is below them."""
    match = re.match(r"\ufeff?---[ \t]*\n(.*?)\n?---[ \t]*(?:\n|$)", text, re.S)
    if not match:
        return {}, text
    properties: dict = {}
    key = None
    for line in match[1].splitlines():
        entry = re.match(r"\s*-\s+(.*)$", line)
        if entry and key:
            if not isinstance(properties[key], list):
                properties[key] = []
            properties[key].append(_scalar(entry[1]))
            continue
        pair = re.match(r"([^\s:#][^:]*):(?:\s+(.*))?$", line)
        if not pair:
            continue
        key, value = pair[1].strip().casefold(), (pair[2] or "").strip()
        if value.startswith("[") and value.endswith("]") and not value.startswith("[["):
            properties[key] = [_scalar(part) for part in value[1:-1].split(",") if part.strip()]
        else:
            properties[key] = _scalar(value)
    return properties, text[match.end() :]


def _word(value) -> str:
    return (value[0] if isinstance(value, list) and value else str(value or "")).strip().casefold()


def _title(properties: dict, path: str) -> str:
    title = properties.get("title")
    return plain(title)[:80] if isinstance(title, str) and title.strip() else Path(path).stem[:80]


def fill_dates(text: str, moment: datetime) -> str:
    """{{week}}, {{year}}, {{month}}, {{day}} and {{date}}. Beside a week, the year is the year of that week."""
    week = moment.isocalendar()
    year = week.year if re.search(r"\{\{\s*week\s*\}\}", text) else moment.year
    words = {
        "week": f"{week.week:02d}",
        "year": str(year),
        "month": f"{moment.month:02d}",
        "day": f"{moment.day:02d}",
        "date": moment.date().isoformat(),
    }
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: words.get(m[1].lower(), m[0]), text)


# ---------- Markdown ----------
_LINK = re.compile(r"\[\[([^\[\]]+)\]\]")


def _link_text(match: re.Match) -> str:
    target, _, shown = match[1].replace("\\|", "|").partition("|")
    return shown or target.split("#")[0].rsplit("/", 1)[-1] or target.lstrip("#")


def links(text: str) -> list[str]:
    """The notes a text links to."""
    found = _LINK.findall(re.sub(r"!\[\[[^\]]*\]\]", "", text))
    return [link.replace("\\|", "|").split("|")[0].split("#")[0] for link in found]


def plain(text: str) -> str:
    """Markdown as the words a reader sees. Panel typefaces have no emoji, so those go too."""
    text = re.sub(r"%%.*?%%|<!--.*?-->", "", text)
    text = re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)", "", text)
    text = _LINK.sub(_link_text, text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<br\s*/?>", " · ", text, flags=re.I)
    text = re.sub(r"</?[a-zA-Z][^>]*>", "", text)
    text = re.sub(r"(\*\*|__|~~|==|`)(.+?)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])([*_])(?=\S)(.+?)(?<=\S)\1(?![\w*])", r"\2", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|~=])", r"\1", text)
    text = "".join(c for c in text if not _is_emoji(c))
    return " ".join(unicodedata.normalize("NFC", text).split())


def _is_emoji(char: str) -> bool:
    code = ord(char)
    return (
        code >= 0x1F000
        or code in (0x200D, 0xFE0F, 0x20E3)
        or 0x2600 <= code <= 0x27BF
        or 0x2B00 <= code <= 0x2BFF
    )


def section(body: str, heading: str) -> str | None:
    """What is under the first heading with this text, up to the next heading of the same level."""
    wanted, level, lines = _same(plain(heading)), 0, []
    for line in _outside_code(body):
        match = re.match(r"(#{1,6})\s+(.*?)\s*#*$", line)
        if match and level and len(match[1]) <= level:
            break
        if level:
            lines.append(line)
        elif match and (name := _same(plain(match[2]))) and (name == wanted or name.startswith(wanted + " ")):
            level = len(match[1])
    return "\n".join(lines) if level else None


def _outside_code(body: str) -> list[str]:
    """The lines without code blocks: queries of plug-ins such as Dataview are not something to show."""
    lines, fence = [], None
    for line in body.splitlines():
        mark = re.match(r"\s*(```+|~~~+)", line)
        if mark and fence is None:
            fence = mark[1][:3]
        elif mark and mark[1].startswith(fence):
            fence = None
        elif fence is None:
            lines.append(line)
    return lines


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|")
    line = re.sub(r"(?<!\\)\|$", "", line)
    # A bar inside a link is not the end of a cell, also when it has no backslash.
    line = _LINK.sub(lambda m: m[0].replace("\\|", "\0").replace("|", "\0"), line)
    return [cell.replace("\0", "|").strip() for cell in re.split(r"(?<!\\)\|", line)]


def table(body: str) -> tuple[list[str], list[list[str]]] | None:
    """The first table: its head and its rows, still as Markdown."""
    lines = _outside_code(body)
    for index in range(1, len(lines)):
        if (
            "|" in lines[index - 1]
            and re.fullmatch(r"[\s|:-]*-[\s|:-]*", lines[index])
            and "|" in lines[index]
        ):
            head, rows = _cells(lines[index - 1]), []
            for line in lines[index + 1 :]:
                if "|" not in line:
                    break
                cells = _cells(line)
                rows.append((cells + [""] * len(head))[: len(head)])
            return head, rows
    return None


def _columns(head: list[str], wanted) -> list[int]:
    """Which columns to show: those the screen note names, else all."""
    if not wanted:
        return list(range(len(head)))
    names = [_same(plain(cell)) for cell in head]
    wanted = [wanted] if isinstance(wanted, str) else wanted
    missing = next((name for name in wanted if _same(plain(name)) not in names), None)
    if missing is not None:
        raise VaultError(f"The table has no column “{plain(missing)}”")
    return [names.index(_same(plain(name))) for name in wanted]


def _entry(line: str) -> tuple[str, bool | None] | None:
    """A list line: its text, and for a task whether it is done."""
    match = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(?:\[(.)\]\s+)?(.*)$", line)
    if not match:
        return None
    return match[2], None if match[1] is None else match[1] != " "


def _weekday(text: str, moment: datetime) -> int | None:
    """Monday is 0. A date counts only in the week of `moment`."""
    text = plain(text)
    found = re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", text)
    if found:
        try:
            day = date(*map(int, found.groups()))
        except ValueError:
            return None
        return day.weekday() if day.isocalendar()[:2] == moment.isocalendar()[:2] else None
    word = re.match(r"[^\W\d_]+", text)
    return _DAY_INDEX.get(word[0].casefold()) if word else None


def _without_parts(text: str) -> str:
    """A dish without the recipes it is made of: "Pie ([[Puff pastry]])" is "Pie"."""
    return re.sub(r"\s*\([^()]*\[\[[^\]]*\]\][^()]*\)", "", text)


def week(body: str, columns, moment: datetime) -> list[list[str]]:
    """Seven days, each [what, detail] as Markdown: from a table, from "- Monday: …", or from day headings."""
    days: list[list[list[str]]] = [[[], []] for _ in range(7)]

    def add(index: int | None, *parts: str) -> None:
        for place, part in enumerate(parts[:2]):
            if index is not None and part.strip():
                days[index][place].append(part.strip())

    found = table(body)
    if found:
        head, rows = found
        order = _columns(head, columns)
        for row in rows:
            add(_weekday(row[order[0]], moment), *(row[i] for i in order[1:3]))
    else:
        current = None
        for line in _outside_code(body):
            heading, entry = re.match(r"#{1,6}\s+(.*)$", line), _entry(line)
            text = heading[1] if heading else entry[0] if entry else line.strip()
            name, colon, rest = re.sub(r"\*\*|__", "", text).partition(":")
            index = _weekday(name, moment)
            if index is not None and (colon or heading):
                current = index
                add(index, rest)
            elif heading:
                current = None
            elif text:
                add(current, text)
    return [[" + ".join(what), " · ".join(detail)] for what, detail in days]


def entries(body: str, columns=None) -> list[dict]:
    """The lines of a list or the rows of a table: {t: text, done: true, false or null}."""
    found = table(body)
    if found:
        head, rows = found
        order = _columns(head, columns)
        texts = [(" · ".join(filter(None, (plain(row[i]) for i in order))), None) for row in rows]
    else:
        texts = [(plain(entry[0]), entry[1]) for entry in map(_entry, _outside_code(body)) if entry]
    return [{"t": text[:200], "done": done} for text, done in texts if text]


def blocks(body: str) -> list[dict]:
    """A note as a page: headings (h), paragraphs (p), list lines (li, with done for tasks) and table rows."""
    result: list[dict] = []
    lines, rows, skip = _outside_code(body), table(body), 0
    joining = False
    for index, line in enumerate(lines):
        if skip:
            skip -= 1
            continue
        heading, entry = re.match(r"(#{1,6})\s+(.*?)\s*#*$", line), _entry(line)
        if not line.strip() or re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            joining = False
            continue
        if (
            rows
            and "|" in line
            and index + 1 < len(lines)
            and re.fullmatch(r"[\s|:-]*-[\s|:-]*", lines[index + 1])
        ):
            head, body_rows = table("\n".join(lines[index:])) or ([], [])
            skip, joining = 1 + len(body_rows), False
            for row in body_rows:
                text = " · ".join(filter(None, map(plain, row)))
                if text:
                    result.append({"k": "li", "t": text[:300], "done": None})
            continue
        if heading:
            block = {"k": "h", "t": plain(heading[2])[:120]}
        elif entry:
            block = {"k": "li", "t": plain(entry[0])[:300], "done": entry[1]}
        else:
            text = plain(re.sub(r"^\s*>\s?(\[![^\]]*\][+-]?)?", "", line))
            if joining and result and text:
                result[-1]["t"] = f"{result[-1]['t']} {text}"[:600]
                continue
            block = {"k": "p", "t": text[:600]}
        if block["t"]:
            result.append(block)
            joining = block["k"] == "p"
    return result


# ---------- a screen note, filled ----------
def _choice(properties: dict, name: str, allowed: tuple[str, ...], default: str) -> str:
    value = _word(properties.get(name)) or default
    if value != default and value not in allowed:
        raise VaultError(
            f"“{name}: {value}” is not possible. Choose {', '.join(allowed[:-1])} or {allowed[-1]}"
        )
    return value


def _monday(vault: Vault, properties: dict, sunday: datetime) -> list[str]:
    """What comes after a Sunday: it is in the note of the next week, when there is one already."""
    source, monday = properties.get("from"), sunday + timedelta(days=1)
    if not isinstance(source, str) or fill_dates(source, monday) == fill_dates(source, sunday):
        return ["", ""]
    wanted = _LINK.sub(lambda m: m[1].replace("\\|", "|").split("|")[0], source)
    found = vault.find(fill_dates(wanted, monday).partition("#")[0])
    heading = properties.get("section")
    try:
        body = split_note(vault.read(found))[1] if found else ""
        if isinstance(heading, str) and heading.strip():
            body = section(body, fill_dates(heading, monday)) or ""
        what, detail = week(body, properties.get("columns"), monday)[0]
    except VaultError:  # next week's note may be half written: today's dish matters more
        return ["", ""]
    return [plain(_without_parts(what))[:240], plain(detail)[:160]]


def fill(vault: Vault, path: str, moment: datetime) -> dict:
    """What a screen shows for this screen note: the look, and the content as one JSON text."""
    if path not in vault.paths.values():
        raise VaultError(f"The note “{Path(path).stem}” is not in the vault any more")
    properties, body = split_note(vault.read(path))
    if "eink" not in properties:
        raise VaultError(f"The note “{Path(path).stem}” has no property “eink”")
    layout = _choice(properties, "eink", LAYOUTS, "")
    if not layout:
        raise VaultError("Give “eink” a value: week, today, list or note")
    colours = {field: _choice(properties, name, COLOURS, default) for name, (field, default) in _LOOK.items()}
    size = _choice(properties, "size", ("s", "m", "l"), "m").upper()
    values = {
        "obsidian_note": path,
        "title": fill_dates(_title(properties, path), moment),
        "layout": layout,
        **colours,
        "typeface": _choice(properties, "font", ("sans", "serif", "mono"), "sans"),
        "weight": _choice(properties, "weight", ("regular", "bold"), "regular"),
        "scale": size,
        "language": _choice(properties, "language", ("en", "nl", "de"), "en"),
    }
    columns = properties.get("columns")
    source = properties.get("from")
    if isinstance(source, list):
        source = source[0] if source else ""
    # Drawn again later, such as when the vault cannot be read, it is still the menu of this day.
    content: dict = {"date": moment.date().isoformat()}
    if source:
        wanted = _LINK.sub(lambda m: m[1].replace("\\|", "|").split("|")[0], source)
        wanted, _, part = fill_dates(wanted, moment).partition("#")
        found = vault.find(wanted)
        if found is None:
            # No week menu yet is no fault: say so, rather than keep showing last week's.
            content["missing"] = wanted.rsplit("/", 1)[-1].replace("*", "").strip()
            values["content"] = json.dumps(content, ensure_ascii=False)
            return values
        _, body = split_note(vault.read(found))
        properties.setdefault("section", part)
    heading = properties.get("section")
    if isinstance(heading, str) and heading.strip():
        body = section(body, fill_dates(heading, moment))
        if body is None:
            raise VaultError(f"The note has no heading “{plain(heading)}”")

    if layout in ("week", "today"):
        days = week(body, columns, moment)
        shown = [[plain(_without_parts(what))[:240], plain(detail)[:160]] for what, detail in days]
        if layout == "week":
            content["days"] = shown
        else:
            now = moment.weekday()
            content["today"] = shown[now]
            content["next"] = shown[now + 1] if now < 6 else _monday(vault, properties, moment)
            content["items"] = []
            part = properties.get("show")
            if isinstance(part, str) and part.strip():
                for link in links(_without_parts(days[now][0])):
                    note = vault.find(link)
                    text = section(split_note(vault.read(note))[1], part) if note else None
                    # Without what stands between brackets: a screen has room for the short version.
                    lines = (re.sub(r"\s*\([^()]*\)", "", entry["t"]) for entry in entries(text or ""))
                    content["items"] += [line[:90] for line in lines if line.strip()]
            content["left"] = max(0, len(content["items"]) - MAX_ITEMS)
            content["items"] = content["items"][:MAX_ITEMS]
    elif layout == "list":
        items = entries(body, columns)
        if _word(properties.get("done")) not in ("show", "true", "yes"):
            items = [item for item in items if not item["done"]]
        content["items"], content["left"] = items[:MAX_ITEMS], max(0, len(items) - MAX_ITEMS)
    else:
        content["blocks"] = blocks(body)[:MAX_ITEMS]
    values["content"] = json.dumps(content, ensure_ascii=False)
    return values


# ---------- examples to copy into Obsidian ----------
EXAMPLES = [
    {
        "id": "week",
        "name": "Week menu",
        "text": """---
eink: week
title: Week menu
from: Recipes/Week menu/{{year}}-W{{week}}*
section: Meals
columns: [Day, Recipe, Note]
header: black
highlight: yellow
---
Shows the seven days of the table under "Meals" in this week's note, with today marked.
""",
    },
    {
        "id": "today",
        "name": "Today's recipe",
        "text": """---
eink: today
title: Tonight
from: Recipes/Week menu/{{year}}-W{{week}}*
section: Meals
columns: [Day, Recipe, Note]
show: Ingredients
header: red
---
Shows today's dish. The recipe it links to gives the list under "Ingredients".
""",
    },
    {
        "id": "list",
        "name": "List",
        "text": """---
eink: list
title: To do
header: red
---
- [ ] Tasks you tick off disappear
- [ ] Or read another note with "from"
""",
    },
    {
        "id": "note",
        "name": "Page",
        "text": """---
eink: note
title: Good to know
header: yellow
---
## Wi-Fi for guests
Ask us for the password.

## Bins
- Tuesday: paper
- Friday: glass
""",
    },
]
