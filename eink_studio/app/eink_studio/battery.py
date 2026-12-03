"""Battery-life estimates from user-measured PicPak values."""

from __future__ import annotations

from math import isfinite
from typing import Any


class BatteryProfileError(ValueError):
    """Invalid battery measurement or scheduling input."""


def _number(value: Any, name: str, low: float, high: float) -> float:
    if isinstance(value, bool):
        raise BatteryProfileError(f"{name} must be a number")
    try:
        result = float(value)
    except (TypeError, ValueError) as err:
        raise BatteryProfileError(f"{name} must be a number") from err
    if not isfinite(result) or not low <= result <= high:
        raise BatteryProfileError(f"{name} must be between {low:g} and {high:g}")
    return result


def validate_profile(payload: dict) -> dict[str, float]:
    """Validate measured capacity and current/charge values in mAh and mA."""
    if not isinstance(payload, dict):
        raise BatteryProfileError("Battery profile must be an object")
    capacity = _number(payload.get("capacity_mah"), "Battery capacity (mAh)", 1, 50000)
    sleep_current = _number(payload.get("sleep_current_ma"), "Sleep current (mA)", 0, 5000)
    refresh_charge = _number(payload.get("refresh_charge_mah"), "Charge per screen refresh (mAh)", 0, 1000)
    reserve = _number(payload.get("reserve_percent", 0), "Battery reserve (%)", 0, 90)
    if sleep_current == 0 and refresh_charge == 0:
        raise BatteryProfileError("Enter a sleep current or refresh charge greater than zero")
    return {
        "capacity_mah": capacity,
        "sleep_current_ma": sleep_current,
        "refresh_charge_mah": refresh_charge,
        "reserve_percent": reserve,
    }


def estimate(profile: dict, interval_minutes: int) -> dict[str, float | int]:
    """Estimate runtime assuming one full refresh per interval and constant sleep draw."""
    if (
        isinstance(interval_minutes, bool)
        or not isinstance(interval_minutes, int)
        or not 1 <= interval_minutes <= 10080
    ):
        raise BatteryProfileError("Refresh interval must be between 1 minute and 7 days")
    profile = validate_profile(profile)
    usable_capacity = profile["capacity_mah"] * (1 - profile["reserve_percent"] / 100)
    average_current = profile["sleep_current_ma"] + profile["refresh_charge_mah"] * (60 / interval_minutes)
    hours = usable_capacity / average_current
    return {
        "interval_minutes": interval_minutes,
        "usable_capacity_mah": round(usable_capacity, 2),
        "average_current_ma": round(average_current, 4),
        "estimated_hours": round(hours, 1),
        "estimated_days": round(hours / 24, 2),
    }
