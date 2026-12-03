"""Unit tests for read-only ICS URL and VEVENT handling."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from eink_studio.ics import IcsError, load_url, parse_events, save_url, validate_url  # noqa: E402


class IcsTests(unittest.TestCase):
    def test_webcal_url_is_normalized_and_unsafe_url_forms_are_rejected(self):
        self.assertEqual(
            validate_url("webcal://calendar.example/feed.ics?secret=abc"),
            "https://calendar.example/feed.ics?secret=abc",
        )
        for value in (
            "file:///tmp/calendar.ics",
            "http://user:pass@calendar.local/feed",
            "http://calendar.local/feed#frag",
        ):
            with self.subTest(value=value), self.assertRaises(IcsError):
                validate_url(value)

    def test_source_url_is_stored_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            save_url(root, "https://calendar.example/private.ics?token=x")
            self.assertEqual(load_url(root), "https://calendar.example/private.ics?token=x")
            self.assertEqual((root / "ics-source.json").stat().st_mode & 0o777, 0o600)

    def test_parser_handles_timed_all_day_and_escaped_summary(self):
        now = datetime(2026, 11, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VEVENT",
            "DTSTART;TZID=Europe/Amsterdam:20261130T093000",
            r"SUMMARY:Coffee\, with a guest",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "DTSTART;VALUE=DATE:20261201",
            "SUMMARY:Day off",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
        payload = ("\r\n".join(lines) + "\r\n").encode()
        events = parse_events(payload, days=3, now=now)
        self.assertEqual([event["summary"] for event in events], ["Coffee, with a guest", "Day off"])
        self.assertEqual(events[0]["start"]["dateTime"], "2026-11-30T09:30:00+01:00")
        self.assertEqual(events[1]["start"]["date"], "2026-12-01")

    def test_daily_count_and_exdate_are_expanded(self):
        now = datetime(2026, 11, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        payload = (
            "\r\n".join(
                [
                    "BEGIN:VCALENDAR",
                    "BEGIN:VEVENT",
                    "DTSTART;TZID=Europe/Amsterdam:20261130T093000",
                    "RRULE:FREQ=DAILY;COUNT=4",
                    "EXDATE;TZID=Europe/Amsterdam:20261201T093000",
                    "SUMMARY:Medication",
                    "END:VEVENT",
                    "END:VCALENDAR",
                    "",
                ]
            )
        ).encode()
        events = parse_events(payload, days=3, now=now)
        self.assertEqual(
            [event["start"]["dateTime"] for event in events],
            [
                "2026-11-30T09:30:00+01:00",
                "2026-12-02T09:30:00+01:00",
            ],
        )

    def test_weekly_byday_and_until_are_expanded(self):
        now = datetime(2026, 11, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        payload = (
            "\r\n".join(
                [
                    "BEGIN:VCALENDAR",
                    "BEGIN:VEVENT",
                    "DTSTART;TZID=Europe/Amsterdam:20261130T093000",
                    "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261207T083000Z",
                    "SUMMARY:Workout",
                    "END:VEVENT",
                    "END:VCALENDAR",
                    "",
                ]
            )
        ).encode()
        events = parse_events(payload, days=8, now=now)
        self.assertEqual(
            [event["start"]["dateTime"] for event in events],
            [
                "2026-11-30T09:30:00+01:00",
                "2026-12-02T09:30:00+01:00",
                "2026-12-07T09:30:00+01:00",
            ],
        )

    def test_unsupported_recurrence_fails_explicitly(self):
        payload = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261130T170000Z\r\nRRULE:FREQ=HOURLY;COUNT=2\r\nSUMMARY:Hourly\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        with self.assertRaisesRegex(IcsError, "DAILY, WEEKLY, MONTHLY, or YEARLY"):
            parse_events(payload, now=datetime(2026, 11, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam")))

    def test_monthly_day_31_skips_short_months(self):
        now = datetime(2026, 3, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        payload = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=Europe/Amsterdam:20260131T090000\r\nRRULE:FREQ=MONTHLY;COUNT=3\r\nSUMMARY:Month end\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        events = parse_events(payload, days=3, now=now)
        self.assertEqual([event["start"]["dateTime"] for event in events], ["2026-03-31T09:00:00+02:00"])

    def test_monthly_last_friday_and_yearly_leap_day(self):
        now = datetime(2026, 12, 20, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        monthly = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=Europe/Amsterdam:20261127T180000\r\nRRULE:FREQ=MONTHLY;BYDAY=-1FR;COUNT=3\r\nSUMMARY:Last Friday\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        events = parse_events(monthly, days=10, now=now)
        self.assertEqual([event["start"]["dateTime"] for event in events], ["2026-12-25T18:00:00+01:00"])

        leap = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20240229\r\nRRULE:FREQ=YEARLY;COUNT=3\r\nSUMMARY:Leap day\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        leap_events = parse_events(
            leap, days=3, now=datetime(2028, 2, 28, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        )
        self.assertEqual([event["start"]["date"] for event in leap_events], ["2028-02-29"])

    def test_yearly_first_weekday_rule(self):
        now = datetime(2026, 12, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        payload = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=Europe/Amsterdam:20260105T090000\r\nRRULE:FREQ=YEARLY;BYDAY=1MO;COUNT=3\r\nSUMMARY:Eerste maandag\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        events = parse_events(payload, days=10, now=now)
        self.assertEqual([event["start"]["dateTime"] for event in events], ["2027-01-04T09:00:00+01:00"])

    def test_bysetpos_selects_last_weekday_of_month(self):
        now = datetime(2026, 2, 26, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))
        payload = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=Europe/Amsterdam:20260130T170000\r\nRRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1\r\nSUMMARY:Last business day\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        events = parse_events(payload, days=3, now=now)
        self.assertEqual([event["start"]["dateTime"] for event in events], ["2026-02-27T17:00:00+01:00"])

    def test_cancelled_events_and_detached_recurrence_overrides(self):
        cancelled = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261130T170000Z\r\nSTATUS:CANCELLED\r\nSUMMARY:Geannuleerd\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        self.assertEqual(
            parse_events(cancelled, now=datetime(2026, 11, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam"))), []
        )
        lines = [
            "BEGIN:VCALENDAR",
            "BEGIN:VEVENT",
            "UID:weekly-1",
            "DTSTART;TZID=Europe/Amsterdam:20261130T090000",
            "RRULE:FREQ=WEEKLY;COUNT=3",
            "SUMMARY:Workout",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:weekly-1",
            "RECURRENCE-ID;TZID=Europe/Amsterdam:20261207T090000",
            "DTSTART;TZID=Europe/Amsterdam:20261208T110000",
            "SUMMARY:Rescheduled workout",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:weekly-1",
            "RECURRENCE-ID;TZID=Europe/Amsterdam:20261214T090000",
            "STATUS:CANCELLED",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
        events = parse_events(
            "\r\n".join(lines).encode(),
            days=14,
            now=datetime(2026, 11, 30, 8, 0, tzinfo=ZoneInfo("Europe/Amsterdam")),
        )
        self.assertEqual(
            [(event["summary"], event["start"]["dateTime"]) for event in events],
            [
                ("Workout", "2026-11-30T09:00:00+01:00"),
                ("Rescheduled workout", "2026-12-08T11:00:00+01:00"),
            ],
        )

    def test_parser_rejects_non_calendar_payload(self):
        with self.assertRaises(IcsError):
            parse_events(b"not a calendar")


if __name__ == "__main__":
    unittest.main(verbosity=2)
