"""The message of a rule: a Notification in the library with words of your own.

The words can hold {name} and {value}, for what the rule is about. They are filled in when the rule goes off, with the
time next to them. The item keeps the words as you wrote them; what fills them in stands beside them, so every
screen and every later drawing says the same."""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException

from . import ha_client
from .config import Settings
from .designs_store import _store_design
from .refresh import _render_item
from .render import render_flat
from .render.templates import create_template
from .storage import _read_json, file_lock

COLOURS = ("red", "yellow", "black")
PLACES = ("{name}", "{value}")


def words(raw) -> dict:
    """The words and the colour of a message, as its item keeps them; 422 when they cannot be used."""
    if not isinstance(raw, dict):
        raise HTTPException(422, "Write the message as a title and a text")
    title, text, colour = raw.get("title"), raw.get("text") or "", raw.get("colour", "red")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 80:
        raise HTTPException(422, "Write a message of up to 80 characters")
    if not isinstance(text, str) or len(text.strip()) > 200:
        raise HTTPException(422, "Use up to 200 characters for the second line of the message")
    if colour not in COLOURS:
        raise HTTPException(422, "Choose red, yellow or black for the message")
    return {"title": title.strip(), "subtitle": text.strip(), "header_colour": colour}


def _item(settings: Settings, design_id: str | None) -> dict | None:
    """This item, when it is a notification."""
    name = design_id if isinstance(design_id, str) else ""
    item = _read_json(settings.data_dir / "designs" / name / "design.json", None) or {}
    return item if item.get("template") == "notification" else None


def is_message(settings: Settings, design_id: str | None) -> bool:
    return _item(settings, design_id) is not None


def has_places(settings: Settings, design_id: str | None) -> bool:
    """Its words hold a place for what the rule is about."""
    config = (_item(settings, design_id) or {}).get("config") or {}
    return any(place in str(config.get(key) or "") for key in ("title", "subtitle") for place in PLACES)


def make(settings: Settings, name: str, values: dict) -> dict:
    picture = create_template("notification", values)
    return _store_design(
        settings,
        name,
        render_flat(picture.tobytes()),
        template_id="notification",
        template_values=values,
        source_image=picture,
        design_type="notification",
    )


def write(settings: Settings, design_id: str, values: dict, now: datetime) -> None:
    """Draw the message again with these words, also where it is on a screen. Nothing when it says so already."""
    path = settings.data_dir / "designs" / design_id / "design.json"
    with file_lock(path):
        item = _item(settings, design_id)
        before = (item or {}).get("config") or {}
        if item and {**before, **values} != before:
            _render_item(settings, path.parent, item, {**before, **values}, now, None)


def _with_unit(row: dict) -> str:
    """31°C and 60%, which stay on one line; other units stand apart, as in 450 W."""
    return f"{row['value']}{'' if row['unit'][:1] in '°%' else ' '}{row['unit']}"


def about(seen: dict[str, dict | None], now: datetime) -> dict:
    """What fills in the words: the names and values of these entities, and when it was."""
    shown = [ha_client._sensor_display({"entity_id": id_, **(entity or {})}) for id_, entity in seen.items()]
    return {
        "about_name": ", ".join(row["name"] for row in shown),
        "about_value": ", ".join(_with_unit(row) for row in shown),
        "about_at": now.replace(tzinfo=None).isoformat(timespec="minutes"),
    }
