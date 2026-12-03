"""Read-only ICS feed support for upcoming agenda text in templates."""

from __future__ import annotations

import json
import os
import re
import calendar
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_ICS_BYTES = 2 * 1024 * 1024


class IcsError(Exception):
    """Sanitized ICS feed configuration or fetch error."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(_NoRedirect())


def validate_url(value: str) -> str:
    """Normalize a URL (including common webcal links) without exposing it."""
    if not isinstance(value, str) or len(value) > 2048:
        raise IcsError("Enter a valid ICS feed URL")
    url = value.strip()
    if url.lower().startswith("webcal://"):
        url = "https://" + url[9:]
    try:
        parsed = urlsplit(url)
        _ = parsed.port
    except ValueError as err:
        raise IcsError("Enter a valid ICS feed URL") from err
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise IcsError("Use an http(s) or webcal URL without a username or password")
    if parsed.fragment:
        raise IcsError("The ICS feed URL cannot contain a fragment")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))


def save_url(data_dir: Path, value: str) -> None:
    url = validate_url(value)
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "ics-source.json"
    temporary = target.with_suffix(".json.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump({"url": url}, stream)
    os.chmod(temporary, 0o600)
    temporary.replace(target)


def load_url(data_dir: Path) -> str | None:
    try:
        value = json.loads((data_dir / "ics-source.json").read_text(encoding="utf-8"))
        return validate_url(value.get("url"))
    except (OSError, ValueError, AttributeError, IcsError):
        return None


def fetch(url: str) -> bytes:
    req = Request(validate_url(url), headers={"Accept": "text/calendar, text/plain;q=0.9"})
    try:
        with _OPENER.open(req, timeout=12) as response:
            payload = response.read(MAX_ICS_BYTES + 1)
            if len(payload) > MAX_ICS_BYTES:
                raise IcsError("ICS feed exceeds 2 MB")
            if not payload:
                raise IcsError("ICS feed is empty")
            return payload
    except HTTPError as err:
        raise IcsError(f"ICS server returned HTTP {err.code}") from err
    except URLError as err:
        raise IcsError("ICS server is unreachable") from err
    except TimeoutError as err:
        raise IcsError("ICS server timed out") from err


def _unescape(value: str) -> str:
    return (
        value.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def _parse_start(property_line: str, raw: str, local_tz) -> tuple[datetime, bool]:
    params = property_line.split(";")[1:]
    tzid = next(
        (part.split("=", 1)[1].strip('"') for part in params if part.upper().startswith("TZID=")), None
    )
    if re.fullmatch(r"\d{8}", raw):
        parsed_date = datetime.strptime(raw, "%Y%m%d").date()
        return datetime.combine(parsed_date, time.min, tzinfo=local_tz), True
    match = re.fullmatch(r"(\d{8}T\d{6})(Z?)", raw)
    if not match:
        raise ValueError("Unsupported DTSTART value")
    parsed = datetime.strptime(match.group(1), "%Y%m%dT%H%M%S")
    if match.group(2):
        return parsed.replace(tzinfo=timezone.utc).astimezone(local_tz), False
    zone = local_tz
    if tzid:
        try:
            zone = ZoneInfo(tzid)
        except ZoneInfoNotFoundError:
            zone = local_tz
    return parsed.replace(tzinfo=zone).astimezone(local_tz), False


def _rule_parts(value: str) -> dict[str, str]:
    parts: dict[str, str] = {}
    for item in value.split(";"):
        if "=" not in item:
            raise IcsError("ICS feed contains an invalid RRULE")
        key, content = item.split("=", 1)
        key = key.upper()
        if key in parts or not content:
            raise IcsError("ICS feed contains an invalid RRULE")
        parts[key] = content.upper()
    if parts.get("FREQ") not in {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}:
        raise IcsError("This ICS recurrence is not supported; use DAILY, WEEKLY, MONTHLY, or YEARLY")
    allowed = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
    if set(parts) - allowed:
        raise IcsError("These ICS recurrence options are not supported")
    if parts.get("WKST", "MO") not in _WEEKDAYS:
        raise IcsError("ICS recurrence contains an invalid week start")
    for field in ("INTERVAL", "COUNT"):
        if field in parts and (not parts[field].isdigit() or int(parts[field]) < 1):
            raise IcsError("ICS recurrence contains an invalid interval or count")
    if "COUNT" in parts and "UNTIL" in parts:
        raise IcsError("ICS recurrence cannot use COUNT and UNTIL at the same time")
    if "BYDAY" in parts:
        for day in parts["BYDAY"].split(","):
            match = re.fullmatch(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)", day)
            if not match:
                raise IcsError("This ICS BYDAY rule is not supported")
            ordinal = int(match.group(1)) if match.group(1) else None
            if ordinal is not None:
                limit = (
                    5
                    if parts["FREQ"] == "MONTHLY" or parts["FREQ"] == "YEARLY" and "BYMONTH" in parts
                    else 53
                )
                if parts["FREQ"] in {"DAILY", "WEEKLY"} or ordinal == 0 or abs(ordinal) > limit:
                    raise IcsError("This ordinal ICS BYDAY rule is not supported")
    for value in parts.get("BYMONTHDAY", "").split(",") if "BYMONTHDAY" in parts else []:
        if not re.fullmatch(r"[+-]?\d{1,2}", value) or int(value) == 0 or abs(int(value)) > 31:
            raise IcsError("ICS recurrence contains an invalid BYMONTHDAY")
    for value in parts.get("BYMONTH", "").split(",") if "BYMONTH" in parts else []:
        if not value.isdigit() or not 1 <= int(value) <= 12:
            raise IcsError("ICS recurrence contains an invalid BYMONTH")
    if "BYSETPOS" in parts:
        values = parts["BYSETPOS"].split(",")
        if not any(field in parts for field in ("BYDAY", "BYMONTHDAY", "BYMONTH")):
            raise IcsError("BYSETPOS requires another BY rule")
        if any(
            not re.fullmatch(r"[+-]?\d{1,3}", value) or int(value) == 0 or abs(int(value)) > 366
            for value in values
        ):
            raise IcsError("ICS recurrence contains an invalid BYSETPOS")
    if parts["FREQ"] == "WEEKLY" and "BYMONTHDAY" in parts:
        raise IcsError("BYMONTHDAY is not supported with weekly recurrence")
    return parts


_WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _weekday_tokens(value: str | None) -> list[tuple[int, int | None]] | None:
    if value is None:
        return None
    parsed = []
    for token in value.split(","):
        match = re.fullmatch(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)", token)
        if match:
            parsed.append((_WEEKDAYS[match.group(2)], int(match.group(1)) if match.group(1) else None))
    return parsed


def _matches_weekday_ordinal(candidate: date, weekday: int, ordinal: int, *, yearly: bool) -> bool:
    if candidate.weekday() != weekday:
        return False
    if yearly:
        if ordinal > 0:
            first = date(candidate.year, 1, 1)
            first_match = 1 + ((weekday - first.weekday()) % 7)
            position = 1 + (candidate.timetuple().tm_yday - first_match) // 7
        else:
            last = date(candidate.year, 12, 31)
            last_match = last.timetuple().tm_yday - ((last.weekday() - weekday) % 7)
            position = -1 - (last_match - candidate.timetuple().tm_yday) // 7
    else:
        month_days = calendar.monthrange(candidate.year, candidate.month)[1]
        if ordinal > 0:
            position = 1 + (candidate.day - 1) // 7
        else:
            last_match = month_days - (
                (date(candidate.year, candidate.month, month_days).weekday() - weekday) % 7
            )
            position = -1 - (last_match - candidate.day) // 7
    return position == ordinal


def _expand_rule(
    start: datetime, rule_value: str, *, current: datetime, days: int, all_day: bool, local_tz
) -> list[datetime]:
    rule = _rule_parts(rule_value)
    interval = int(rule.get("INTERVAL", "1"))
    count_limit = int(rule["COUNT"]) if "COUNT" in rule else None
    until = None
    if "UNTIL" in rule:
        try:
            until, _ = _parse_start("UNTIL", rule["UNTIL"], local_tz)
        except ValueError as err:
            raise IcsError("ICS recurrence contains an invalid end date") from err
    weekdays = _weekday_tokens(rule.get("BYDAY"))
    if rule["FREQ"] == "WEEKLY" and weekdays is None:
        weekdays = [(start.weekday(), None)]
    week_start = _WEEKDAYS[rule.get("WKST", "MO")]
    start_week = start.date() - timedelta(days=(start.weekday() - week_start) % 7)
    lower = current.date() if all_day else current
    upper = current + timedelta(days=days)
    if rule["FREQ"] == "DAILY":
        scan_end = upper.date()
    elif rule["FREQ"] == "WEEKLY":
        week_end = upper.date() + timedelta(days=(6 - ((upper.date().weekday() - week_start) % 7)))
        scan_end = week_end
    elif rule["FREQ"] == "MONTHLY":
        scan_end = date(upper.year, upper.month, calendar.monthrange(upper.year, upper.month)[1])
    else:
        scan_end = date(upper.year, 12, 31)
    candidates: list[datetime] = []
    cursor = start.date()
    # Bound work for malformed feeds whose DTSTART is implausibly far in the past.
    for _ in range(200_001):
        candidate = start.replace(year=cursor.year, month=cursor.month, day=cursor.day)
        if until is not None and candidate > until:
            break
        day_offset = (cursor - start.date()).days
        if cursor == start.date():
            matches = True  # DTSTART is the first member of its recurrence set.
        elif rule["FREQ"] == "DAILY":
            matches = day_offset % interval == 0
        elif rule["FREQ"] == "WEEKLY":
            week_start_date = cursor - timedelta(days=(cursor.weekday() - week_start) % 7)
            week_offset = (week_start_date - start_week).days // 7
            matches = week_offset % interval == 0
        elif rule["FREQ"] == "MONTHLY":
            month_offset = (cursor.year - start.year) * 12 + cursor.month - start.month
            matches = month_offset % interval == 0
        else:
            matches = (cursor.year - start.year) % interval == 0
        if matches and "BYMONTH" in rule:
            matches = cursor.month in {int(value) for value in rule["BYMONTH"].split(",")}
        if matches and "BYMONTHDAY" in rule:
            month_days = calendar.monthrange(cursor.year, cursor.month)[1]
            valid_days = {
                int(value) if int(value) > 0 else month_days + int(value) + 1
                for value in rule["BYMONTHDAY"].split(",")
            }
            matches = cursor.day in valid_days
        if matches and weekdays is not None:
            ordinal_scope_year = rule["FREQ"] == "YEARLY" and "BYMONTH" not in rule
            matches = any(
                cursor.weekday() == weekday
                and (
                    ordinal is None
                    or _matches_weekday_ordinal(cursor, weekday, ordinal, yearly=ordinal_scope_year)
                )
                for weekday, ordinal in weekdays
            )
        if matches and "BYMONTHDAY" not in rule and "BYDAY" not in rule:
            if rule["FREQ"] == "MONTHLY":
                matches = cursor.day == start.day
            elif rule["FREQ"] == "YEARLY":
                matches = cursor.month == start.month and cursor.day == start.day
        if matches:
            if candidate >= start:
                candidates.append(candidate)
        if cursor >= scan_end:
            break
        cursor += timedelta(days=1)
    else:
        raise IcsError("ICS recurrence starts too far in the past to expand safely")
    if "BYSETPOS" in rule:
        groups: dict[object, list[datetime]] = {}
        for candidate in candidates:
            if rule["FREQ"] == "DAILY":
                group = candidate.date()
            elif rule["FREQ"] == "WEEKLY":
                group = candidate.date() - timedelta(days=(candidate.weekday() - week_start) % 7)
            elif rule["FREQ"] == "MONTHLY":
                group = (candidate.year, candidate.month)
            else:
                group = candidate.year
            groups.setdefault(group, []).append(candidate)
        selected: set[datetime] = set()
        positions = [int(value) for value in rule["BYSETPOS"].split(",")]
        for values in groups.values():
            for position in positions:
                index = position - 1 if position > 0 else len(values) + position
                if 0 <= index < len(values):
                    selected.add(values[index])
        if start in candidates:
            selected.add(start)
        candidates = sorted(selected)
    result: list[datetime] = []
    generated = 0
    for candidate in candidates:
        if until is not None and candidate > until:
            break
        generated += 1
        if count_limit is not None and generated > count_limit:
            break
        in_window = candidate.date() >= lower if all_day else candidate >= lower
        if in_window and candidate < upper:
            result.append(candidate)
    return result


def parse_events(payload: bytes, *, days: int = 3, now: datetime | None = None) -> list[dict]:
    """Parse VEVENT summaries and recurring instances in the requested window."""
    if not 1 <= days <= 14:
        raise IcsError("Choose a range of 1 to 14 days")
    current = now or datetime.now().astimezone()
    if current.tzinfo is None:
        current = current.astimezone()
    local_tz = current.tzinfo
    lines = (
        payload.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    if not any(line.upper() == "BEGIN:VCALENDAR" for line in lines):
        raise IcsError("Source file is not an iCalendar feed")
    unfolded: list[str] = []
    for line in lines:
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)

    components: list[dict[str, list[tuple[str, str]]]] = []
    current_event: dict[str, list[tuple[str, str]]] | None = None
    for line in unfolded:
        if line.upper() == "BEGIN:VEVENT":
            current_event = {}
            continue
        if line.upper() == "END:VEVENT":
            if current_event:
                components.append(current_event)
            current_event = None
            continue
        if current_event is not None and ":" in line:
            prop, raw = line.split(":", 1)
            key = prop.split(";", 1)[0].upper()
            if key in {"DTSTART", "SUMMARY", "RRULE", "EXDATE", "RDATE", "RECURRENCE-ID", "STATUS", "UID"}:
                current_event.setdefault(key, []).append((prop, raw))

    def exception_key(uid: str, value: datetime, is_date: bool) -> tuple[str, bool, str]:
        identity = value.date().isoformat() if is_date else value.astimezone(timezone.utc).isoformat()
        return uid, is_date, identity

    detached_exceptions: set[tuple[str, bool, str]] = set()
    for component in components:
        if component.get("RECURRENCE-ID"):
            uid = component.get("UID", [("", "")])[0][1]
            if not uid:
                raise IcsError("An ICS exception event is missing its UID")
            recurrence_prop, recurrence_raw = component["RECURRENCE-ID"][0]
            recurrence_start, recurrence_is_date = _parse_start(recurrence_prop, recurrence_raw, local_tz)
            detached_exceptions.add(exception_key(uid, recurrence_start, recurrence_is_date))

    events: list[dict] = []
    for component in components:
        try:
            if component.get("STATUS", [("", "")])[0][1].upper() == "CANCELLED":
                continue
            prop, raw = component["DTSTART"][0]
            start, all_day = _parse_start(prop, raw, local_tz)
            summary = _unescape(component.get("SUMMARY", [("", "Event")])[0][1]).strip()[:120]
            occurrences = [start]
            rules = component.get("RRULE", [])
            if len(rules) > 1:
                raise IcsError("An ICS event contains multiple RRULE properties")
            if rules:
                recurring = _expand_rule(
                    start, rules[0][1], current=current, days=days, all_day=all_day, local_tz=local_tz
                )
                occurrences.extend(item for item in recurring if item != start)
            for date_prop, date_list in component.get("RDATE", []):
                for included_raw in date_list.split(","):
                    included, _ = _parse_start(date_prop, included_raw, local_tz)
                    if included not in occurrences:
                        occurrences.append(included)
            for date_prop, date_list in component.get("EXDATE", []):
                for excluded_raw in date_list.split(","):
                    excluded, excluded_all_day = _parse_start(date_prop, excluded_raw, local_tz)
                    if excluded_all_day != all_day:
                        continue
                    occurrences = [
                        item
                        for item in occurrences
                        if (item.date() != excluded.date() if all_day else item != excluded)
                    ]
            uid = component.get("UID", [("", "")])[0][1]
            if uid and not component.get("RECURRENCE-ID"):
                occurrences = [
                    item
                    for item in occurrences
                    if exception_key(uid, item, all_day) not in detached_exceptions
                ]
            # Keep all-day events from today even though midnight has passed.
            lower_bound = current.replace(hour=0, minute=0, second=0, microsecond=0) if all_day else current
            for occurrence in occurrences:
                if lower_bound <= occurrence < current + timedelta(days=days):
                    start_value = occurrence.date().isoformat() if all_day else occurrence.isoformat()
                    start_key = "date" if all_day else "dateTime"
                    events.append({"summary": summary or "Event", "start": {start_key: start_value}})
        except IcsError:
            raise
        except (KeyError, ValueError, OverflowError):
            pass

    def sort_key(event: dict):
        value = next(iter(event["start"].values()))
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            parsed = datetime.combine(date.fromisoformat(value), time.min, tzinfo=local_tz)
        return parsed.replace(tzinfo=local_tz) if parsed.tzinfo is None else parsed.astimezone(local_tz)

    events.sort(key=sort_key)
    return events[:50]
