"""Unit tests for user-calibrated battery runtime estimates."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from eink_studio.battery import BatteryProfileError, estimate, validate_profile  # noqa: E402


class BatteryEstimateTests(unittest.TestCase):
    def test_estimate_uses_reserve_sleep_current_and_refresh_interval(self):
        profile = validate_profile(
            {
                "capacity_mah": 2500,
                "sleep_current_ma": 0.1,
                "refresh_charge_mah": 0.05,
                "reserve_percent": 20,
            }
        )
        hourly = estimate(profile, 60)
        half_hourly = estimate(profile, 30)
        self.assertEqual(hourly["usable_capacity_mah"], 2000)
        self.assertEqual(hourly["average_current_ma"], 0.15)
        self.assertGreater(hourly["estimated_hours"], half_hourly["estimated_hours"])

    def test_rejects_non_finite_or_zero_consumption(self):
        with self.assertRaises(BatteryProfileError):
            validate_profile({"capacity_mah": float("inf"), "sleep_current_ma": 1, "refresh_charge_mah": 0})
        with self.assertRaises(BatteryProfileError):
            validate_profile({"capacity_mah": 2000, "sleep_current_ma": 0, "refresh_charge_mah": 0})

    def test_rejects_invalid_refresh_interval(self):
        profile = {"capacity_mah": 2000, "sleep_current_ma": 1, "refresh_charge_mah": 0}
        for value in (0, 10081, True, 60.5):
            with self.subTest(interval=value), self.assertRaises(BatteryProfileError):
                estimate(profile, value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
