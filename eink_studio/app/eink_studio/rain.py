"""The rain of the next two hours for one place, from Buienradar's rain radar.

A forecast per hour misses showers; the radar sees them coming. Buienradar gives this data away for uses that
are not commercial, as long as it is named as the source: https://www.buienradar.nl/overbuienradar/gratis-weerdata.
It covers the Netherlands and Belgium.

Buienradar gets no more than a place rounded to about a kilometre, and only for items that show this rain. In
Home Assistant that place is its home location; elsewhere it is typed once, in Settings.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .storage import _read_json, write_json

PERIOD = "2 hours"  # the period of a weather item that shows this
DRY = "dry"  # said in one word, so a dry spell never changes the screen
_URL = "https://gps.buienradar.nl/getrr.php"
_LEAST = 77  # what Buienradar calls 0.1 mm per hour; less than that is dry
_STEPS = 24  # of five minutes
_FILE = "rain-location.json"


class RainError(Exception):
    """Why there is no rain forecast, in words for the user."""


class _WithinBuienradar(HTTPRedirectHandler):
    """The address Buienradar documents sends on to another one of its own. The place goes nowhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(".buienradar.nl"):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = build_opener(_WithinBuienradar())


def rounded(latitude, longitude) -> tuple[float, float]:
    """This place to about a kilometre."""
    try:
        place = round(float(latitude), 2), round(float(longitude), 2)
    except (TypeError, ValueError) as err:
        raise RainError("There is no location yet") from err
    if not (-90 <= place[0] <= 90 and -180 <= place[1] <= 180):
        raise RainError("This is not a place on the map")
    return place


def parse_place(text) -> tuple[float, float]:
    """Coordinates as a map gives them: "52.10, 5.18", also with decimal commas."""
    number = r"(-?\d{1,3}(?:[.,]\d+)?)"
    found = re.fullmatch(rf"\s*{number}\s*[,;\s]\s*{number}\s*", text) if isinstance(text, str) else None
    if not found:
        raise RainError("Type the location as two numbers, such as 52.10, 5.18")
    return rounded(*(part.replace(",", ".") for part in found.groups()))


def load_place(data_dir: Path) -> tuple[float, float] | None:
    saved = _read_json(data_dir / _FILE, None)
    if not isinstance(saved, dict):
        return None
    try:
        return rounded(saved.get("latitude"), saved.get("longitude"))
    except RainError:
        return None


def save_place(data_dir: Path, place: tuple[float, float]) -> None:
    write_json(data_dir / _FILE, {"latitude": place[0], "longitude": place[1]})


def forget_place(data_dir: Path) -> None:
    (data_dir / _FILE).unlink(missing_ok=True)


def fetch(place: tuple[float, float]) -> str:
    """Buienradar's answer: a line per five minutes, "077|13:05"."""
    query = urlencode({"lat": f"{place[0]:.2f}", "lon": f"{place[1]:.2f}"})
    try:
        with _OPENER.open(Request(f"{_URL}?{query}", headers={"Accept": "text/plain"}), timeout=12) as answer:
            return answer.read(4096).decode("ascii", "replace")
    except HTTPError as err:
        if err.code == 404:
            raise RainError("Buienradar covers the Netherlands and Belgium, not this location") from err
        raise RainError(f"Buienradar answered with an error ({err.code})") from err
    except (URLError, TimeoutError, OSError) as err:
        raise RainError("Buienradar cannot be reached") from err


def rain_text(answer: str) -> str:
    """One line per five minutes, "13:05|3.9" in mm per hour, or DRY when none of them has rain.

    The times stay as Buienradar gives them: every place it covers has the same time, whatever the clock of
    the computer this runs on is set to."""
    lines, wet = [], False
    for value, hour, minute in re.findall(r"^\s*(\d{1,3})\|(\d\d):(\d\d)\s*$", answer, re.M)[:_STEPS]:
        if int(hour) > 23 or int(minute) > 59:
            continue
        amount = 10 ** ((int(value) - 109) / 32) if int(value) >= _LEAST else 0
        wet = wet or amount > 0
        lines.append(f"{hour}:{minute}|{amount:.1f}")
    if not lines:
        raise RainError("Buienradar gave no rain forecast")
    return "\n".join(lines) if wet else DRY
