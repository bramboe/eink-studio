"""The electricity prices of a day, from the list that a Home Assistant price sensor keeps in its attributes.

Every integration names that list differently: Nord Pool (`raw_today`), ENTSO-e (`prices_today`), EPEX Spot
(`data`), Frank Energie (`prices`) and Zonneplan (`forecast`). They have in common that each entry has a
start and a price, so that is what is looked for.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

_STARTS = ("start", "start_time", "from", "time", "datetime", "startsAt")
_PRICES = ("value", "price", "price_per_kwh", "total", "electricity_price", "price_ct_per_kwh")
_ZONNEPLAN = 10_000_000  # it lists its prices in units of this part of a euro
_SYMBOLS = {"EUR": "€", "GBP": "£", "USD": "$"}
# From this hour on the prices of tomorrow are more useful than those of today.
EVENING = 20


def _entry(item) -> tuple[datetime, float] | None:
    if not isinstance(item, dict):
        return None
    start = next((item[key] for key in _STARTS if item.get(key)), None)
    keys = (*_PRICES, *(key for key in item if str(key).endswith("per_kwh")))
    key = next((key for key in keys if _is_number(item.get(key))), None)
    if start is None or key is None:
        return None
    try:
        moment = datetime.fromisoformat(str(start).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None
    price = float(item[key])
    if key == "electricity_price" and isinstance(item[key], int) and abs(price) >= 1000:
        price /= _ZONNEPLAN
    return moment, price / 100 if "ct_per_kwh" in key else price


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _per_day(attributes: dict, now: datetime) -> dict[date, dict[datetime, float]]:
    days: dict[date, dict[datetime, float]] = {}
    for listed in attributes.values():
        entries = [_entry(item) for item in listed] if isinstance(listed, list) else []
        if len(entries) < 2 or None in entries:
            continue
        for moment, price in entries:
            days.setdefault(moment.date(), {}).setdefault(moment, price)
    for name, ahead in (("today", 0), ("tomorrow", 1)):  # Nord Pool also has them without their hours
        listed, day = attributes.get(name), now.date() + timedelta(days=ahead)
        if day in days or not isinstance(listed, list) or not 23 <= len(listed) <= 100:
            continue
        if all(_is_number(price) for price in listed):
            midnight = datetime(day.year, day.month, day.day).astimezone()
            days[day] = {midnight + timedelta(seconds=n): price for n, price in enumerate(listed)}
    # A list of what is still to come misses the morning: half a day would look like a whole one.
    return {day: found for day, found in days.items() if len(found) >= 23 and min(found).hour == 0}


def day_prices(state: dict, now: datetime) -> dict[str, str] | None:
    """What an electricity item shows: the prices of today, or from the evening on those of tomorrow.
    None: this sensor does not list its prices."""
    attributes = state.get("attributes") if isinstance(state, dict) else None
    if not isinstance(attributes, dict):
        return None
    now, unit = now.astimezone(), str(attributes.get("unit_of_measurement") or "")
    if "m³" in unit or "m3" in unit:  # the prices of gas
        return None
    days = _per_day(attributes, now)
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    day = tomorrow if now.hour >= EVENING and tomorrow in days else today
    if day not in days:
        return None
    money, _, per = unit.partition("/")
    factor = (0.01 if money.strip().lower() in ("ct", "cent", "cents", "c", "¢") else 1) * (
        0.001 if per.strip().lower() == "mwh" else 1
    )
    money = str(attributes.get("currency") or money).strip()
    currency = (
        "€" if factor in (0.01, 0.00001) and not attributes.get("currency") else _SYMBOLS.get(money, money)
    )
    currency = currency if len(currency) <= 1 else f"{currency[:4]} "
    ordered = [price * factor for _, price in sorted(days[day].items())]
    return {
        "day": day.isoformat(),
        "prices": " ".join(f"{price:.4f}".rstrip("0").rstrip(".") for price in ordered),
        "currency": currency or "€",
    }
