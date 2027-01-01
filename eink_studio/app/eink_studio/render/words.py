"""The words that items add by themselves, such as the days, in the language chosen in Settings.

The texts of the app itself are English. Live sources keep their own fixed words in English too ("Today",
"No events"), so what is stored does not depend on the language; they are translated when an item is drawn.
"""

from __future__ import annotations

from datetime import date

from ..config import Settings
from ..storage import _read_json, write_json

LANGUAGES = {"en": "English", "nl": "Nederlands"}

_DUTCH = {
    # Titles an item starts with.
    "Weekly menu": "Weekmenu",
    "Agenda": "Agenda",
    "Weather": "Weer",
    "Home": "Thuis",
    "Reminders": "Herinneringen",
    "Shopping list": "Boodschappen",
    "Notification": "Melding",
    "New notification": "Nieuwe melding",
    "Temperature": "Temperatuur",
    "Living room": "Woonkamer",
    # Fixed texts.
    "Today": "Vandaag",
    "today": "vandaag",
    "around {}": "rond {}",
    "on {}": "op {}",
    "week {}": "week {}",
    "+{} more": "+{} meer",
    "No events": "Geen afspraken",
    "No open items": "Niets te doen",
    "Nothing on this list": "Niets op deze lijst",
    "No forecast yet": "Nog geen verwachting",
    "No rain expected": "Geen regen verwacht",
    "Rain {}": "Regen {}",
    "Snow {}": "Sneeuw {}",
    "Warmest {}": "Warmst {}",
    "Gusts {}": "Windstoten {}",
    "No rain in the next two hours": "Geen regen in de komende twee uur",
    "for the next two hours": "de komende twee uur",
    "from {}": "vanaf {}",
    "from {} to {}": "van {} tot {}",
    "until {}": "tot {}",
    "Again {}": "Opnieuw {}",
    "{}, most around {}": "{}, het meest rond {}",
    "Light": "Licht",
    "Moderate": "Matig",
    "Heavy": "Zwaar",
    "Not updated since {}": "Niet bijgewerkt sinds {}",
    "Updated {}": "Bijgewerkt {}",
    "of {} kWh daily target": "van {} kWh per dag",
    "{}% of daily target": "{}% van het dagdoel",
    "Choose a screen note": "Kies een schermnotitie",
    # Days.
    "Holiday": "Vakantie",
    "Tomorrow": "Morgen",
    "In {} days": "Over {} dagen",
    "Choose a date": "Kies een datum",
    "Today!": "Vandaag!",
    "more nights": "nachtjes slapen",
    "more night": "nachtje slapen",
    "more days": "dagen te gaan",
    "more day": "dag te gaan",
    "days ago": "dagen geleden",
    "day ago": "dag geleden",
    "Birthdays": "Verjaardagen",
    "No birthdays yet": "Nog geen verjaardagen",
    "Add a date": "Zet er een datum bij",
    "{} turns {}": "{} wordt {}",
    "{} is {} today!": "{} is vandaag {}!",
    "Waste": "Afval",
    "Put it out tonight": "Vanavond buiten zetten",
    "Put it out today": "Vandaag buiten zetten",
    "Then {}": "Daarna {}",
    "Nothing to put out": "Niets om buiten te zetten",
    "Electricity": "Stroom",
    "Outside": "Buiten",
    "No rooms yet": "Nog geen kamers",
    "no reading": "geen meting",
    "No prices yet": "Nog geen prijzen",
    "Cheapest {}": "Goedkoopst {}",
    "Highest {}": "Duurst {}",
    # The weather.
    "Clear": "Helder",
    "Cloudy": "Bewolkt",
    "Exceptional": "Noodweer",
    "Fog": "Mist",
    "Hail": "Hagel",
    "Heavy rain": "Zware regen",
    "Partly cloudy": "Half bewolkt",
    "Rainy": "Regen",
    "Severe weather": "Noodweer",
    "Sleet": "Natte sneeuw",
    "Snowy": "Sneeuw",
    "Sunny": "Zonnig",
    "Thunderstorm": "Onweer",
    "Windy": "Winderig",
}
# What a sensor that is on or off says. Apart, because "Clear" is something else there than in the weather.
_DUTCH_SENSORS = {
    "On": "Aan",
    "Off": "Uit",
    "Open": "Open",
    "Closed": "Dicht",
    "Wet": "Nat",
    "Dry": "Droog",
    "Motion": "Beweging",
    "Clear": "Niets",
    "Occupied": "Bezet",
    "Home": "Thuis",
    "Away": "Weg",
    "Smoke": "Rook",
    "Gas": "Gas",
    "Problem": "Probleem",
    "OK": "OK",
    "Unsafe": "Onveilig",
    "Safe": "Veilig",
    "Unlocked": "Van slot",
    "Locked": "Op slot",
    "Low": "Laag",
    "Normal": "Normaal",
    "Plugged in": "In stopcontact",
    "Unplugged": "Uit stopcontact",
    "Power": "Stroom",
    "No power": "Geen stroom",
    "Connected": "Verbonden",
    "Disconnected": "Niet verbonden",
    "Running": "Bezig",
    "Light": "Licht",
    "Dark": "Donker",
    "Vibration": "Trilling",
    "Still": "Stil",
    "CO detected": "CO gemeten",
    "Tampered": "Mee geknoeid",
    "Hot": "Heet",
    "Cold": "Koud",
}
_WORDS = {"nl": _DUTCH}
_SENSORS = {"nl": _DUTCH_SENSORS}
_DAYS = {"en": "Mon Tue Wed Thu Fri Sat Sun".split(), "nl": "ma di wo do vr za zo".split()}
_MONTHS = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    "nl": "jan feb mrt apr mei jun jul aug sep okt nov dec".split(),
}

# One app runs in one process, with one household looking at its screens.
_chosen = "en"


def chosen_language() -> str:
    return _chosen


def use_language(language: str) -> None:
    global _chosen
    _chosen = language if language in LANGUAGES else "en"


def saved_language(settings: Settings) -> str:
    saved = _read_json(settings.data_dir / "language.json", {})
    language = saved.get("screens") if isinstance(saved, dict) else None
    return language if language in LANGUAGES else "en"


def save_language(settings: Settings, language: str) -> None:
    if language not in LANGUAGES:
        raise ValueError("Choose one of the languages")
    write_json(settings.data_dir / "language.json", {"screens": language})
    use_language(language)


def word(text, *parts) -> str:
    """This fixed English text in the chosen language, with its parts filled in; other text stays as it is."""
    found = _WORDS.get(_chosen, {}).get(text, text) if isinstance(text, str) else str(text or "")
    return found.format(*parts) if parts else found


def sensor_word(text) -> str:
    return _SENSORS.get(_chosen, {}).get(text, text)


def weekday(index: int) -> str:
    return _DAYS[_chosen][index]


def when(text: str) -> str:
    """A day of a forecast ("Today", "Mon"), or a time, which stays as it is."""
    return weekday(_DAYS["en"].index(text)) if text in _DAYS["en"] else word(text)


def decimal(number: str) -> str:
    """A number such as "21.5" as the chosen language writes it."""
    return number.replace(".", ",") if _chosen == "nl" else number


def day_month(day: date) -> str:
    return f"{day.day} {_MONTHS[_chosen][day.month - 1]}"
