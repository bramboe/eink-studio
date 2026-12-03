from __future__ import annotations

import json
import logging
from datetime import datetime, timezone


from .config import Settings
from .render import render_flat, render_rgb
from .render.templates import TEMPLATE_SPECS, create_template
from .schedule import (
    list_rules,
    save_playlist,
    save_rule,
)
from .devices import (
    display_item,
    list_devices as get_devices,
    set_assignments,
)

from eink_studio.designs_store import _parse_source_refresh, _read_design, _store_design
from eink_studio import ha_client

_LOGGER = logging.getLogger(__name__)


_OUTDOOR_WORDS = ("outdoor", "outside", "buiten", "tuin", "garden", "weather", "weer")
_GENERIC_EXAMPLES = (
    ("A note for today", "text", {"text": "Have a lovely day!", "size": "L", "colour_scheme": "black-white"}),
    (
        "Agenda",
        "agenda",
        {
            "calendar": "Family",
            "events": "08:15  School run\n12:30  Lunch with Sam\n16:00  Swimming\n19:30  Book club",
        },
    ),
    ("Shopping list", "reminders", {"list": "Shopping list", "items": "Milk\nEggs\nBread\nCoffee\nApples"}),
    (
        "Weekly menu",
        "weekly_menu",
        {"days": "Pasta pesto\nTomato soup\nTacos\nCurry\nSalad\nPizza\nLeftovers"},
    ),
    ("Front door", "notification", {"title": "Front door is open", "subtitle": "Since 5 minutes"}),
)


def _store_example(
    settings: Settings, name: str, template_id: str, values: dict, refresh: dict | None
) -> dict:
    spec = next(item for item in TEMPLATE_SPECS if item["id"] == template_id)
    image = create_template(template_id, values)
    result = (render_rgb if spec.get("type") == "photo" else render_flat)(image.tobytes())
    return _store_design(
        settings,
        name,
        result,
        template_id=template_id,
        template_values=values,
        source_refresh=refresh,
        source_image=image,
        design_type=spec.get("type"),
    )


async def _examples_from_home_assistant(settings: Settings) -> list[tuple[str, str, dict, dict | None]]:
    """Examples built from the user's own Home Assistant: their best sensor, first calendar, shopping list
    and home name. Each source that is missing is simply skipped."""
    now = datetime.now().astimezone()
    examples: list[tuple[str, str, dict, dict | None]] = []

    async def live(template_id: str, values: dict, key: str, entity_id: str, interval: int):
        refresh = _parse_source_refresh(
            json.dumps({"enabled": True, "interval_minutes": interval, key: entity_id}), template_id
        )
        return await ha_client._live_values(settings, template_id, values, refresh, now, picked=True), refresh

    try:
        config = await ha_client._ha_api_get(settings, "config")
        home = str(config.get("location_name") or "").strip()
    except Exception:  # noqa: BLE001 - a greeting is optional
        home = ""
    examples.append(
        (
            f"Welcome to {home}" if home else "A note for today",
            "text",
            {
                "text": f"Welcome to {home}!" if home else "Have a lovely day!",
                "size": "L",
                "colour_scheme": "black-white",
            },
            None,
        )
    )

    try:
        sensors = [entry for entry in await ha_client._ranked_sensors(settings) if entry["value"] != "—"]
        best = (
            next(
                (
                    e
                    for e in sensors
                    if e["device_class"] == "temperature"
                    and any(w in f"{e['name']} {e['area']} {e['entity_id']}".lower() for w in _OUTDOOR_WORDS)
                ),
                None,
            )
            or next((e for e in sensors if e["device_class"] == "temperature"), None)
            or (sensors[0] if sensors else None)
        )
        if best:
            values, refresh = await live("sensor", {"alert": "auto"}, "sensor_entity", best["entity_id"], 15)
            examples.append(
                (
                    " · ".join(part for part in (values.get("friendly_name"), values.get("subline")) if part)
                    or best["name"],
                    "sensor",
                    values,
                    refresh,
                )
            )
    except Exception as err:  # noqa: BLE001 - skip this example
        _LOGGER.info("No sensor example: %s", err)

    states = []
    try:
        states = [item for item in await ha_client._ha_api_get(settings, "states") if isinstance(item, dict)]
    except Exception as err:  # noqa: BLE001
        _LOGGER.info("Could not read Home Assistant states for examples: %s", err)
    calendars = [item["entity_id"] for item in states if item.get("entity_id", "").startswith("calendar.")]
    todos = [item for item in states if item.get("entity_id", "").startswith("todo.")]
    if calendars:
        try:
            values, refresh = await live("agenda", {"show": "3 days"}, "calendar_entity", calendars[0], 60)
            examples.append((values.get("calendar") or "Agenda", "agenda", values, refresh))
        except Exception as err:  # noqa: BLE001
            _LOGGER.info("No agenda example: %s", err)
    if todos:

        def named(*words):
            return next(
                (
                    t["entity_id"]
                    for t in todos
                    if any(  # noqa: E731
                        w
                        in f"{t['entity_id']} {(t.get('attributes') or {}).get('friendly_name', '')}".lower()
                        for w in words
                    )
                ),
                None,
            )

        shopping = named("shopping", "boodschap") or todos[0]["entity_id"]
        try:
            values, refresh = await live("reminders", {}, "todo_entity", shopping, 30)
            examples.append((values.get("list") or "Shopping list", "reminders", values, refresh))
        except Exception as err:  # noqa: BLE001
            _LOGGER.info("No reminders example: %s", err)
        menu = named("menu", "eten", "maaltijd", "meal", "dinner", "recept")
        if menu:
            try:
                values, refresh = await live(
                    "weekly_menu", {"source": "Home Assistant todo"}, "todo_entity", menu, 60
                )
                examples.append(("Weekly menu", "weekly_menu", values, refresh))
            except Exception as err:  # noqa: BLE001
                _LOGGER.info("No menu example: %s", err)
    if not any(template_id == "weekly_menu" for _, template_id, _, _ in examples):
        examples.append(("Weekly menu", "weekly_menu", dict(_GENERIC_EXAMPLES[3][2]), None))
    return examples


async def _add_examples(settings: Settings, *, first_run: bool = False) -> list[dict]:
    """Create example items: from Home Assistant in app mode (falling back to generic ones), generic standalone.

    The items also go into an "Examples" playlist. On the first run it plays on every screen that shows
    nothing yet, so a new installation has content straight away; added later, it plays nowhere until you choose."""
    examples = []
    if settings.supervisor_token:
        try:
            examples = await _examples_from_home_assistant(settings)
        except Exception as err:  # noqa: BLE001 - fall back to generic examples
            _LOGGER.warning("Could not build examples from Home Assistant: %s", err)
    if len(examples) < 2:
        examples = [
            (name, template_id, dict(values), None) for name, template_id, values in _GENERIC_EXAMPLES
        ]
    created = []
    for name, template_id, values, refresh in examples:
        try:
            created.append(_store_example(settings, name[:80], template_id, values, refresh))
        except Exception as err:  # noqa: BLE001 - one bad example must not stop the rest
            _LOGGER.warning("Could not create example %s: %s", name, err)
    (settings.data_dir / "examples_added").write_text(
        datetime.now(timezone.utc).isoformat(), encoding="utf-8"
    )
    items = [item for item in created if item.get("type") != "notification"]  # notifications belong in rules
    if items:
        try:
            free = (
                [device["id"] for device in get_devices(settings) if not device.get("assignment")]
                if first_run
                else []
            )
            playlist = save_playlist(
                settings,
                {
                    "name": "Examples",
                    "design_ids": [item["id"] for item in items],
                    "interval_seconds": 3600,
                    "target_device_ids": free,
                    "enabled": True,
                },
            )
            if free:
                set_assignments(settings, free, {"type": "playlist", "playlist_id": playlist["id"]})
                for device_id in free:
                    display_item(
                        settings,
                        device_id,
                        items[0],
                        assignment={"type": "playlist", "playlist_id": playlist["id"]},
                    )
        except Exception as err:  # noqa: BLE001 - the items are there even if the playlist fails
            _LOGGER.warning("Could not create the examples playlist: %s", err)
    if first_run:
        await _ensure_example_rule(settings)
    return created


_DOOR_CLASSES = ("door", "garage_door", "opening", "window")
_FRONT_WORDS = ("front", "voordeur", "main", "hoofd", "entrance", "entree")
RULE_MARKER = "example_rule_added"


def _library(settings: Settings) -> list[dict]:
    root = settings.data_dir / "designs"
    items = []
    for folder in root.iterdir() if root.exists() else []:
        if folder.is_dir():
            try:
                items.append(_read_design(folder))
            except Exception as err:  # noqa: BLE001 - skip unreadable items
                _LOGGER.debug("Skipping unreadable item %s: %s", folder.name, err)
    return items


async def _door_sensor(settings: Settings) -> dict | None:
    """The most likely front door (or any door/window contact) in Home Assistant, if there is one."""
    try:
        states = await ha_client._ha_api_get(settings, "states")
    except Exception as err:  # noqa: BLE001
        _LOGGER.info("No door sensor for the example rule: %s", err)
        return None
    doors = [
        item
        for item in states
        if isinstance(item, dict)
        and str(item.get("entity_id", "")).startswith("binary_sensor.")
        and (item.get("attributes") or {}).get("device_class") in _DOOR_CLASSES
        and item.get("state") in {"on", "off"}
    ]

    def rank(item: dict) -> tuple:
        attrs = item.get("attributes") or {}
        text = f"{item['entity_id']} {attrs.get('friendly_name', '')}".lower()
        return (
            attrs.get("device_class") != "door",
            not any(w in text for w in _FRONT_WORDS),
            item["entity_id"],
        )

    return min(doors, key=rank) if doors else None


async def _add_example_rule(settings: Settings) -> dict | None:
    """One example rule, so the Rules page never starts empty. It is saved switched off: it shows how a
    rule reads and can be tried with Test now, but never takes over a screen until you turn it on.

    In Home Assistant it uses a door contact (door opens, show a notice until it closes); otherwise a
    morning agenda at 07:30."""
    marker = settings.data_dir / RULE_MARKER
    try:
        library = _library(settings)
        targets = [device["id"] for device in get_devices(settings)]
        door = await _door_sensor(settings) if settings.supervisor_token else None
        if door:
            name = str((door.get("attributes") or {}).get("friendly_name") or door["entity_id"])[:60]
            item = _store_example(
                settings,
                f"{name} is open"[:80],
                "notification",
                {"title": f"{name} is open", "subtitle": "Shown until it is closed again"},
                None,
            )
            payload = {
                "name": f"When {name} opens"[:80],
                "trigger": {"type": "state", "entity_id": door["entity_id"], "to_state": "on"},
                "duration": "until_change",
            }
        else:
            item = next((i for i in library if i.get("template") == "agenda"), None)
            item = item or next((i for i in library if i.get("type") != "notification"), None)
            if item is None:
                values = dict(_GENERIC_EXAMPLES[1][2])
                item = _store_example(settings, "Agenda", "agenda", values, None)
            payload = {
                "name": "Morning agenda",
                "trigger": {"type": "time", "at": "07:30"},
                "duration": 1800,
            }
        rule = save_rule(
            settings,
            {
                **payload,
                "design_id": item["id"],
                "target_device_ids": targets,
                "enabled": False,
                "example": True,
            },
        )
    except Exception as err:  # noqa: BLE001 - an example must never break the page
        _LOGGER.warning("Could not create the example rule: %s", err)
        rule = None
    marker.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    return rule


async def _ensure_example_rule(settings: Settings) -> None:
    """Add the example rule once, for new and existing installations alike, when there are no rules."""
    if not (settings.data_dir / RULE_MARKER).exists() and not list_rules(settings):
        await _add_example_rule(settings)
