from __future__ import annotations

import asyncio
import json
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from fastapi import HTTPException

from . import rain, rooms, vault
from .config import Settings
from .prices import day_prices
from .render.dates import waste_ink
from .render.weather import worst
from .ics import IcsError, fetch as fetch_ics, load_url as load_ics_url, parse_events as parse_ics_events


async def _ha_entity(settings: Settings, entity_id: str) -> dict | None:
    """Read a Home Assistant entity, its state and attributes, through the Supervisor proxy if configured."""
    if not settings.supervisor_token:
        return None

    def fetch() -> dict | None:
        request = urllib.request.Request(
            f"http://supervisor/core/api/states/{entity_id}",
            headers={"Authorization": f"Bearer {settings.supervisor_token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                result = json.loads(response.read())
                return result if isinstance(result, dict) else None
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None

    return await asyncio.to_thread(fetch)


async def _ha_api_get(settings: Settings, endpoint: str, query: dict | None = None):
    """Read one Home Assistant REST endpoint using the Supervisor token."""
    if not settings.supervisor_token:
        raise HTTPException(409, "This data source is available only in Home Assistant app mode")

    def fetch():
        suffix = f"?{urlencode(query)}" if query else ""
        request = urllib.request.Request(
            f"http://supervisor/core/api/{endpoint}{suffix}",
            headers={"Authorization": f"Bearer {settings.supervisor_token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as err:
            raise HTTPException(err.code, "Home Assistant rejected the request") from err
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            raise HTTPException(502, "Home Assistant is temporarily unavailable") from err

    return await asyncio.to_thread(fetch)


async def _ha_api_post(
    settings: Settings, endpoint: str, payload: dict, *, return_response: bool = False, timeout: int = 10
):
    """Call a Home Assistant service through the Supervisor API."""
    if not settings.supervisor_token:
        raise HTTPException(409, "This data source is available only in Home Assistant app mode")

    def fetch():
        suffix = "?return_response" if return_response else ""
        request = urllib.request.Request(
            f"http://supervisor/core/api/{endpoint}{suffix}",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.supervisor_token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raise HTTPException(err.code, "Home Assistant rejected the request") from err
        except (urllib.error.URLError, TimeoutError, ValueError) as err:
            raise HTTPException(502, "Home Assistant is temporarily unavailable") from err

    return await asyncio.to_thread(fetch)


# What an item's text field may hold, see designs_store._parse_values.
_TEXT_LIMIT = 1000
_SHOW_DAYS = {"today": 1, "3 days": 3, "week": 7}


def _calendar_text(events: list[dict], limit: int = 12) -> str:
    """One line per event. What does not fit is counted on a last line, "+3 more"."""
    lines = []
    for event in events:
        start_data = event.get("start") or {}
        if isinstance(start_data, dict):
            start = start_data.get("dateTime") or start_data.get("date") or ""
        else:
            start = str(start_data)
        try:
            if "T" in start:
                value = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone()
                label = value.strftime("%d-%m %H:%M")
            else:
                value = date.fromisoformat(start)
                label = value.strftime("%d-%m")
        except (ValueError, TypeError):
            label = ""
        summary = str(event.get("summary") or "Event").replace("\n", " ")[:120]
        lines.append(f"{label}  {summary}".strip())
    shown = lines[:limit]
    while len("\n".join(shown)) > _TEXT_LIMIT - 12:
        shown.pop()
    if len(shown) < len(lines):
        shown.append(f"+{len(lines) - len(shown)} more")
    return "\n".join(shown) or "No events"


# Collections are weeks apart, so a waste item looks further ahead than an agenda.
_WASTE_DAYS = 35


def _waste_text(events: list[dict]) -> str:
    """One line per collection, "2026-01-05 Paper". In a calendar with other events, only the waste counts."""
    found = []
    for event in events:
        start = _event_time(event.get("start"))
        if start is not None:
            found.append((start.date(), " ".join(str(event.get("summary") or "").split())[:60]))
    waste = [entry for entry in found if waste_ink(entry[1])]
    lines = [f"{day.isoformat()} {name}".strip() for day, name in sorted(set(waste or found))]
    while len("\n".join(lines)) > _TEXT_LIMIT:
        lines.pop()
    return "\n".join(lines)


def _event_time(value) -> datetime | None:
    """A Home Assistant event's start or end in local time; a date without a time is that day's midnight."""
    if isinstance(value, dict):
        value = value.get("dateTime") or value.get("date")
    try:
        moment = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.astimezone()


def _menu_week(current: datetime) -> tuple[datetime, datetime]:
    """Monday 00:00 of the current local week, and the Monday after it."""
    today = current.astimezone().date()
    monday = today - timedelta(days=today.weekday())
    return tuple(
        datetime(day.year, day.month, day.day).astimezone() for day in (monday, monday + timedelta(days=7))
    )


def _calendar_menu(events: list[dict], monday: date) -> str:
    """Seven lines, Monday to Sunday: each meal on the day it is planned, "—" for a day without one."""
    days: list[list[str]] = [[] for _ in range(7)]
    for event in events:
        start = _event_time(event.get("start"))
        if start is None:
            continue
        end = _event_time(event.get("end")) or start
        first = (start.date() - monday).days
        # The end is exclusive: an all-day event on Monday ends on Tuesday 00:00.
        last = max(first, ((end - timedelta(microseconds=1)).date() - monday).days)
        summary = " ".join(str(event.get("summary") or "Event").split())[:120]
        for index in range(max(first, 0), min(last, 6) + 1):
            days[index].append(summary)
    return "\n".join(", ".join(meals) or "—" for meals in days)


_ALERT_CLASSES = {
    "problem",
    "smoke",
    "gas",
    "moisture",
    "safety",
    "carbon_monoxide",
    "tamper",
    "heat",
    "cold",
}
_BINARY_WORDS = {
    "door": ("Open", "Closed"),
    "window": ("Open", "Closed"),
    "garage_door": ("Open", "Closed"),
    "opening": ("Open", "Closed"),
    "moisture": ("Wet", "Dry"),
    "motion": ("Motion", "Clear"),
    "occupancy": ("Occupied", "Clear"),
    "presence": ("Home", "Away"),
    "smoke": ("Smoke", "Clear"),
    "gas": ("Gas", "Clear"),
    "problem": ("Problem", "OK"),
    "safety": ("Unsafe", "Safe"),
    "lock": ("Unlocked", "Locked"),
    "battery": ("Low", "Normal"),
    "plug": ("Plugged in", "Unplugged"),
    "power": ("Power", "No power"),
    "connectivity": ("Connected", "Disconnected"),
    "running": ("Running", "Off"),
    "light": ("Light", "Dark"),
    "vibration": ("Vibration", "Still"),
    "carbon_monoxide": ("CO detected", "Clear"),
    "tamper": ("Tampered", "OK"),
    "heat": ("Hot", "Normal"),
    "cold": ("Cold", "Normal"),
}
_SECONDARY_DEVICE_WORDS = (
    "door",
    "window",
    "deur",
    "raam",
    "water",
    "leak",
    "lek",
    "motion",
    "kettle",
    "stagg",
    "cpu",
    "processor",
    "chip",
    "battery",
    "printer",
    "nas",
    "router",
    "fridge",
    "freezer",
)
_SENSOR_PRIORITY = {
    "temperature": 10,
    "humidity": 8,
    "carbon_dioxide": 8,
    "pm25": 7,
    "power": 6,
    "energy": 5,
    "illuminance": 4,
    "pressure": 4,
    "battery": 2,
    "door": 6,
    "window": 6,
    "moisture": 6,
    "smoke": 6,
    "problem": 5,
    "motion": 4,
    "occupancy": 4,
}


_DEVICE_CLASS_TITLES = {
    "temperature": "Temperature",
    "humidity": "Humidity",
    "carbon_dioxide": "CO₂",
    "pm25": "PM2.5",
    "power": "Power",
    "energy": "Energy",
    "illuminance": "Light",
    "pressure": "Pressure",
    "battery": "Battery",
    "door": "Door",
    "window": "Window",
    "moisture": "Leak",
    "smoke": "Smoke",
    "motion": "Motion",
    "occupancy": "Occupancy",
}


def _short_sensor_name(name: str, area: str, device_class: str) -> str:
    """A panel title from a long HA name: 'Aqara - Temperature - Attic - Bedroom Temperature' in
    'Attic Bedroom' becomes 'Temperature'. Brand and room are dropped; the room goes on the detail line."""
    segments = [part.strip() for part in re.split(r"\s+[-–|:]\s+", name) if part.strip()]
    short = segments[-1] if segments else name
    for word in area.split():
        short = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "", short, flags=re.IGNORECASE)
    short = re.sub(r"(?<!\w)['’]s(?!\w)|(?<!\S)&(?!\S)", "", short)
    short = re.sub(r"\s+", " ", short).strip(" -–·")
    if len(short) < 2:
        short = _DEVICE_CLASS_TITLES.get(device_class, "") or (segments[-1] if segments else name)
    return short[:1].upper() + short[1:]


def _sensor_display(entity: dict) -> dict:
    """Turn a Home Assistant sensor state into what the panel shows."""
    entity_id = str(entity.get("entity_id", ""))
    attrs = entity.get("attributes") or {}
    state = str(entity.get("state", ""))
    device_class = str(attrs.get("device_class") or "")
    unit = str(attrs.get("unit_of_measurement") or "")
    value = state
    if state in {"unavailable", "unknown", ""}:
        value, unit = "—", ""
    elif entity_id.startswith("binary_sensor.") and state in {"on", "off"}:
        on, off = _BINARY_WORDS.get(device_class, ("On", "Off"))
        value, unit = (on if state == "on" else off), ""
    elif device_class == "timestamp":
        try:
            value = datetime.fromisoformat(state.replace("Z", "+00:00")).astimezone().strftime("%d-%m %H:%M")
        except ValueError:
            value = state[:40]
    else:
        try:
            value = ("%.1f" % float(state)).rstrip("0").rstrip(".")
        except ValueError:
            value = state[:40]
    return {
        "entity_id": entity_id,
        "name": str(attrs.get("friendly_name") or entity_id),
        "value": value,
        "unit": unit,
        "device_class": device_class,
        "state": state,
        "alert": entity_id.startswith("binary_sensor.") and state == "on" and device_class in _ALERT_CLASSES,
    }


async def _ha_template(settings: Settings, template: str) -> str:
    """Render a Home Assistant template and return the text."""
    if not settings.supervisor_token:
        raise HTTPException(409, "This data source is available only in Home Assistant app mode")

    def fetch():
        request = urllib.request.Request(
            "http://supervisor/core/api/template",
            data=json.dumps({"template": template}).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.supervisor_token}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.read().decode("utf-8")

    return await asyncio.to_thread(fetch)


async def _sensor_areas(settings: Settings) -> dict[str, str]:
    """Area name per sensor entity; empty when HA cannot render it."""
    template = (
        "{%- for s in (states.sensor | list) + (states.binary_sensor | list) -%}"
        "{%- set a = area_name(s.entity_id) -%}{%- if a %}{{ s.entity_id }}\t{{ a }}\n{% endif -%}{%- endfor -%}"
    )
    try:
        text = await _ha_template(settings, template)
    except Exception:  # noqa: BLE001 - areas are a nicety
        return {}
    pairs = (line.split("\t", 1) for line in text.splitlines() if "\t" in line)
    return {entity_id.strip(): area.strip() for entity_id, area in pairs}


async def _ranked_sensors(settings: Settings) -> list[dict]:
    """All sensors and binary sensors with display value, unit and area, most useful first."""
    states = await _ha_api_get(settings, "states")
    areas = await _sensor_areas(settings)
    result = []
    for item in states:
        entity_id = item.get("entity_id", "") if isinstance(item, dict) else ""
        if not entity_id.startswith(("sensor.", "binary_sensor.")):
            continue
        shown = _sensor_display(item)
        area = areas.get(entity_id, "")
        score = _SENSOR_PRIORITY.get(shown["device_class"], 0) + (3 if area else 0)
        label = f"{shown['name']} {entity_id}".lower()
        if shown["device_class"] in {"temperature", "humidity"} and any(
            word in label for word in _SECONDARY_DEVICE_WORDS
        ):
            score -= 6  # a window contact or kettle also reports temperature; prefer real climate sensors
        if any(word in area.lower() for word in ("living", "woonkamer", "lounge")):
            score += 2
        if shown["state"] in {"unavailable", "unknown", ""}:
            score -= 20
        lists_prices = day_prices(item, datetime.now()) is not None
        result.append({**shown, "area": area, "score": score, "prices": lists_prices})
    result.sort(key=lambda entry: (-entry["score"], entry["name"].lower()))
    return result


def _degrees(value) -> str:
    return f"{round(value)}°" if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def _rain(steps: list[dict]) -> str:
    """The rain in these steps: the highest chance, or the amount when the service gives no chance."""
    chances = [
        s["precipitation_probability"] for s in steps if s.get("precipitation_probability") is not None
    ]
    if chances:
        return f"{round(max(chances))}%"
    amount = sum(s.get("precipitation") or 0 for s in steps)
    return f"{amount:.1f} mm" if amount >= 0.05 else ""


_STRONG_GUST = 60  # km/h; gusts below this are not worth a line on a screen
_TO_KMH = {"km/h": 1, "m/s": 3.6, "mph": 1.609, "kn": 1.852, "ft/s": 1.097}


def _gust(source: dict, unit) -> int:
    """The gusts in km/h, to the nearest five so a small change is not a new picture; 0 when they are not strong."""
    speed = source.get("wind_gust_speed")
    if isinstance(speed, bool) or not isinstance(speed, (int, float)):
        return 0
    speed *= _TO_KMH.get(str(unit or "km/h"), 1)
    return round(speed / 5) * 5 if speed >= _STRONG_GUST else 0


def _worst_sky(steps: list[dict], gust: int) -> str:
    skies = [str(step.get("condition") or "") for step in steps]
    if gust:
        skies.append("windy")  # rain, hail and thunder still go before it
    return worst(skies)


async def _forecast_text(
    settings: Settings, entity_id: str, period: str, attrs: dict, current: datetime
) -> str:
    """One line per step, "when|sky|temperature|low|rain|gusts": three hours, a day in steps of three, or a week."""
    weekly = period == "week"
    if not int(attrs.get("supported_features") or 0) & (1 if weekly else 2):
        kind = "daily" if weekly else "hourly"
        raise HTTPException(422, f"This weather service has no {kind} forecast. Choose another period")
    response = await _ha_api_post(
        settings,
        "services/weather/get_forecasts",
        {"entity_id": entity_id, "type": "daily" if weekly else "hourly"},
        return_response=True,
    )
    response = response.get("service_response", response) if isinstance(response, dict) else {}
    steps = []
    for step in (response.get(entity_id) or {}).get("forecast") or []:
        try:
            moment = datetime.fromisoformat(str(step["datetime"]).replace("Z", "+00:00")).astimezone()
        except (KeyError, TypeError, ValueError):
            continue
        today = current.astimezone()
        if moment.date() >= today.date() if weekly else moment > today:
            steps.append((moment, step))
    if not steps:
        raise HTTPException(502, "The weather service gave no forecast")
    size = 3 if period == "day" else 1
    lines = []
    for index in range(0, min(len(steps), {"3 hours": 3, "week": 7}.get(period, 24)), size):
        moment, step = steps[index]
        if weekly:
            when = "Today" if moment.date() == current.astimezone().date() else moment.strftime("%a")
        else:
            when = moment.strftime("%H:%M")
        part = [s for _, s in steps[index : index + size]]
        gust = max(_gust(s, attrs.get("wind_speed_unit")) for s in part)
        warm, low = _degrees(step.get("temperature")), _degrees(step.get("templow"))
        line = "|".join((when, _worst_sky(part, gust), warm, low, _rain(part)))
        lines.append(f"{line}|{gust}" if gust else line)
    return "\n".join(lines)


async def rain_place(settings: Settings) -> tuple[float, float]:
    """The place to ask the rain for: the home location of Home Assistant, or without it the one in Settings."""
    if settings.supervisor_token:
        config = await _ha_api_get(settings, "config")
        return rain.rounded(config.get("latitude"), config.get("longitude"))
    place = rain.load_place(settings.data_dir)
    if not place:
        raise rain.RainError("No location for the rain forecast is set")
    return place


async def _degrees_unit(settings: Settings) -> str:
    """Whether this home counts in °C or °F."""
    config = await _ha_api_get(settings, "config")
    unit = ((config or {}).get("unit_system") or {}).get("temperature")
    return unit if unit == rooms.FAHRENHEIT else rooms.CELSIUS


async def _places(settings: Settings) -> dict[str, tuple[str, str]]:
    """The area and floor of everything that can tell a temperature; empty when HA cannot render it."""
    template = (
        "{%- for s in (states.sensor | list) + (states.climate | list) -%}"
        "{%- if s.domain == 'climate' or s.attributes.device_class == 'temperature' -%}"
        "{%- set area = area_name(s.entity_id) -%}{%- if area %}{{ s.entity_id }}\t{{ area }}\t"
        "{{ (floor_name(s.entity_id) or '') if floor_name is defined else '' }}\n{% endif -%}"
        "{%- endif -%}{%- endfor -%}"
    )
    try:
        text = await _ha_template(settings, template)
    except Exception:  # noqa: BLE001 - without areas there is no proposal, but a room can still be added by hand
        return {}
    lines = (line.split("\t") for line in text.splitlines())
    return {parts[0].strip(): (parts[1].strip(), parts[2].strip()) for parts in lines if len(parts) == 3}


async def room_choices(settings: Settings) -> dict:
    """What an item with the temperature of every room can show: sources for a room, and for outside."""
    unit = await _degrees_unit(settings)
    states = [item for item in await _ha_api_get(settings, "states") if isinstance(item, dict)]
    found = rooms.candidates(states, await _places(settings), unit)
    return {"unit": unit, "rooms": found, "outdoor": rooms.outdoor_choices(states, found, unit)}


async def _room_values(settings: Settings, values: dict, picked: bool) -> dict:
    """The temperatures now. A new item without rooms gets a proposal."""
    chosen, outdoor = rooms.read_rooms(values.get("rooms")), values.get("outdoor")
    unit = values.get("unit")
    if unit not in (rooms.CELSIUS, rooms.FAHRENHEIT):
        unit = await _degrees_unit(settings)
    if picked and not chosen:
        choices = await room_choices(settings)
        chosen = rooms.propose(choices["rooms"])
        if not outdoor and choices["outdoor"]:
            outdoor = choices["outdoor"][0]["entity_id"]
    states = {
        item["entity_id"]: item
        for item in await _ha_api_get(settings, "states")
        if isinstance(item, dict) and "entity_id" in item
    }
    said = rooms.readings_text(chosen, str(outdoor or ""), states, values.get("readings"), unit)
    known = rooms.read_readings(said)
    if chosen and not picked and not any(room.source in known for room in chosen):
        # Such as just after a restart of Home Assistant: the last image stays, and it is asked again soon.
        raise HTTPException(502, "None of the rooms has a temperature now")
    return {"rooms": rooms.rooms_text(chosen), "outdoor": outdoor or "", "unit": unit, "readings": said}


async def _live_values(
    settings: Settings,
    template_id: str,
    values: dict,
    refresh: dict,
    current: datetime,
    *,
    picked: bool = False,
) -> dict:
    """Fill an item's values from its live sources. picked=True also sets titles from the source."""
    values = dict(values)
    if refresh.get("obsidian"):
        note, read = refresh["obsidian"], vault.week_menu if template_id == "weekly_menu" else vault.fill
        # The whole vault is looked through, which can be a slow network folder.
        found = await asyncio.to_thread(
            lambda: read(vault.open_vault(settings.data_dir), note, current.astimezone())
        )
        if template_id != "weekly_menu":
            return found
        if not picked and values.get("title"):
            found.pop("title")
        return {**values, **found, "obsidian_note": note}
    if refresh.get("rooms"):
        return {**values, **await _room_values(settings, values, picked)}
    days = _SHOW_DAYS.get(str(values.get("show", "")), 3)
    if refresh.get("rain"):
        values["period"] = rain.PERIOD  # without a weather service there is nothing else to show
    weather_entity = refresh.get("weather_entity")
    if weather_entity:
        state = await _ha_api_get(settings, f"states/{quote(weather_entity, safe='.')}")
        attrs = state.get("attributes", {})
        if template_id != "weather" or picked or not values.get("location"):
            values["location"] = attrs.get("friendly_name", weather_entity)
        unit = attrs.get("temperature_unit") or attrs.get("unit_of_measurement") or "°C"
        values["temperature"] = (
            f"{attrs['temperature']} {unit}" if attrs.get("temperature") is not None else ""
        )
        values["condition"] = state.get("state", "Unknown")
        if template_id == "weather":
            values["weather_entity_id"] = weather_entity
            temperature = attrs.get("temperature")
            values["temperature"] = _degrees(temperature)
            values["gust"] = str(_gust(attrs, attrs.get("wind_speed_unit")) or "")
            values["forecast"] = values["rain"] = ""
            if values.get("period") != rain.PERIOD:
                values["forecast"] = await _forecast_text(
                    settings, weather_entity, str(values.get("period", "day")), attrs, current
                )
    if template_id == "weather" and values.get("period") == rain.PERIOD:
        answer = await asyncio.to_thread(rain.fetch, await rain_place(settings))
        values["rain"] = rain.rain_text(answer)

    calendar_entity = refresh.get("calendar_entity")
    if calendar_entity:
        start = current.astimezone(timezone.utc)
        end = start + timedelta(days=days)
        if template_id == "weekly_menu":
            start, end = _menu_week(current)
        elif template_id == "waste":
            end = start + timedelta(days=_WASTE_DAYS)
        events = await _ha_api_get(
            settings,
            f"calendars/{quote(calendar_entity, safe='.')}",
            {"start": start.isoformat(), "end": end.isoformat()},
        )
        values["events"] = _waste_text(events) if template_id == "waste" else _calendar_text(events)
        values["calendar_entity_id"] = calendar_entity
        if template_id == "weekly_menu":
            values["days"] = _calendar_menu(events, start.date())
        if picked and template_id == "agenda":
            state = await _ha_api_get(settings, f"states/{quote(calendar_entity, safe='.')}")
            values["calendar"] = (state.get("attributes") or {}).get("friendly_name", calendar_entity)

    if refresh.get("ics"):
        ics_url = load_ics_url(settings.data_dir)
        if not ics_url:
            raise IcsError("No ICS feed is connected")
        payload = await asyncio.to_thread(fetch_ics, ics_url)
        waste = template_id == "waste"
        events = parse_ics_events(payload, days=_WASTE_DAYS if waste else days, now=current)
        values["events"] = _waste_text(events) if waste else _calendar_text(events)

    if refresh.get("sensor_entity"):
        entity_id = refresh["sensor_entity"]
        if template_id == "prices":
            state = await _ha_api_get(settings, f"states/{quote(entity_id, safe='.')}")
            found = day_prices(state, current)
            if found is None:
                raise HTTPException(422, "This sensor does not list the prices of today per hour")
            return {**values, **found, "entity_id": entity_id}
        shown = _sensor_display(await _ha_api_get(settings, f"states/{quote(entity_id, safe='.')}"))
        values.update(
            {
                "entity_id": entity_id,
                "value": shown["value"],
                "unit": shown["unit"],
                "alert_active": "true" if shown["alert"] else "false",
            }
        )
        if picked:
            area = (await _sensor_areas(settings)).get(entity_id, "")
            values["friendly_name"] = _short_sensor_name(shown["name"], area, shown["device_class"])
            values["subline"] = area
        elif not values.get("friendly_name"):
            values["friendly_name"] = shown["name"]

    if refresh.get("todo_entity"):
        entity_id = refresh["todo_entity"]
        response = await _ha_api_post(
            settings, "services/todo/get_items", {"entity_id": entity_id}, return_response=True
        )
        response = response.get("service_response", response) if isinstance(response, dict) else {}
        list_data = response.get(entity_id, {}) if isinstance(response, dict) else {}
        tasks = [
            item.get("summary", "")
            for item in list_data.get("items", [])
            if isinstance(item, dict) and item.get("status") != "completed"
        ]
        values["todo_entity_id"] = entity_id
        if template_id == "reminders":
            values["items"] = "\n".join(tasks) or "Nothing on this list"
            if picked or not values.get("list"):
                state = await _ha_api_get(settings, f"states/{quote(entity_id, safe='.')}")
                values["list"] = (state.get("attributes") or {}).get("friendly_name", entity_id)
        elif template_id == "weekly_menu":
            values["days"] = "\n".join(tasks[:7])
    return values
