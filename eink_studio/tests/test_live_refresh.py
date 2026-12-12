"""Live items: when a screen is touched, how failures are retried, and how old content is marked."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eink_studio" / "app"))

from eink_studio import activity, ha_client  # noqa: E402
from eink_studio.config import Settings  # noqa: E402
from eink_studio.ics import IcsError  # noqa: E402
from eink_studio.main import create_app  # noqa: E402
from eink_studio.refresh import _note_failure, _refresh_dynamic_designs  # noqa: E402
from eink_studio.render import templates  # noqa: E402
from eink_studio.render.templates import create_template  # noqa: E402

START = datetime(2026, 12, 9, 12, 0).astimezone()  # a Wednesday


def _settings(folder: str) -> Settings:
    return Settings(
        data_dir=Path(folder),
        log_level="error",
        install_integration=False,
        supervisor_token="test",
        ha_config_dir=None,
    )


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.settings = _settings(self.tempdir.name)
        self.client = TestClient(create_app(self.settings))
        self.values = {"list": "Shopping", "items": "Milk\nBread"}
        self.item = self.add("reminders", self.values, todo_entity="todo.shopping")
        self.refresh(START)  # the first refresh sets the day
        self.folder = self.settings.data_dir / "designs" / self.item

    def tearDown(self):
        self.tempdir.cleanup()

    def add(self, template, values, **source):
        saved = self.client.post(
            "/api/designs/template",
            data={
                "name": "Live",
                "template_id": template,
                "values": json.dumps(values),
                "source_refresh": json.dumps({"enabled": True, "interval_minutes": 60, **source}),
            },
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        self.client.post("/api/devices/simulator/show", json={"design_id": saved.json()["id"]})
        return saved.json()["id"]

    def refresh(self, at, *, error=None, **changes):
        live = AsyncMock(side_effect=error, return_value={**self.values, **changes})
        with patch.object(ha_client, "_live_values", live):
            asyncio.run(_refresh_dynamic_designs(self.settings, at))
        return live.await_count

    def design(self):
        return json.loads((self.folder / "design.json").read_text())

    def shown(self):
        return sum(entry["kind"] == "shown" for entry in activity.read(self.settings, "simulator"))

    def fail_until_stale(self, first=60):
        """Attempts at each retry moment; the last one is past half an hour of failing."""
        before = self.shown()
        for minutes in (0, 1, 3, 7, 15, 31):
            self.assertEqual(self.shown(), before)  # a hiccup costs no refresh
            with self.assertLogs("eink_studio.refresh", "WARNING"):
                self.refresh(START + timedelta(minutes=first + minutes), error=OSError("down"))
        self.assertIn("stale_since", self.design())

    def test_unchanged_content_leaves_the_screen_alone(self):
        before, drawn = self.shown(), self.design()["updated_at"]
        self.assertEqual(self.refresh(START + timedelta(hours=1)), 1)
        self.assertEqual(self.shown(), before)
        self.assertEqual(self.design()["updated_at"], drawn)
        self.refresh(START + timedelta(hours=2), items="Eggs")
        self.assertEqual(self.shown(), before + 1)

    def test_a_new_day_draws_again(self):
        before = self.shown()
        self.refresh(START + timedelta(days=1))
        self.assertEqual(self.shown(), before + 1)

    def test_failures_are_retried_soon_then_less_often(self):
        with self.assertLogs("eink_studio.refresh", "WARNING"):
            self.refresh(START + timedelta(minutes=60), error=OSError("down"))
        self.assertEqual(self.refresh(START + timedelta(minutes=60, seconds=45)), 0)
        with self.assertLogs("eink_studio.refresh", "WARNING"):
            self.assertEqual(self.refresh(START + timedelta(minutes=61), error=OSError("down")), 1)
        self.assertEqual(self.refresh(START + timedelta(minutes=62)), 0)
        self.assertEqual(self.refresh(START + timedelta(minutes=63)), 1)
        self.assertIsNone(self.design()["source_refresh_error"])
        self.assertNotIn("source_refresh_retry_at", self.design())
        self.assertEqual(self.refresh(START + timedelta(minutes=122)), 0)  # back to the interval

    def test_retry_never_waits_longer_than_the_interval_and_429_pauses(self):
        metadata = {"source_refresh_failures": 5000}
        _note_failure(metadata, OSError("down"), timedelta(minutes=15), START)
        self.assertEqual(metadata["source_refresh_retry_at"], (START + timedelta(minutes=15)).isoformat())
        ics = IcsError("ICS server returned HTTP 429")
        ics.__cause__ = type("Busy", (Exception,), {"code": 429})()
        for err in (HTTPException(429, "busy"), ics):
            metadata = {}
            _note_failure(metadata, err, timedelta(minutes=15), START)
            self.assertEqual(metadata["source_refresh_retry_at"], (START + timedelta(minutes=30)).isoformat())

    def test_old_content_is_marked_once_and_cleared(self):
        before, frame = self.shown(), (self.folder / "frame.bin").read_bytes()
        self.fail_until_stale()
        self.assertEqual(self.design()["stale_since"], START.isoformat())
        self.assertNotEqual((self.folder / "frame.bin").read_bytes(), frame)
        self.assertEqual(self.shown(), before + 1)
        with self.assertLogs("eink_studio.refresh", "WARNING"):
            self.refresh(START + timedelta(hours=5), error=OSError("down"))
        self.assertEqual(self.shown(), before + 1)
        self.refresh(START + timedelta(hours=7))
        self.assertNotIn("stale_since", self.design())
        self.assertEqual((self.folder / "frame.bin").read_bytes(), frame)
        self.assertEqual(self.shown(), before + 2)

    def test_editing_retries_at_once_and_switching_off_clears_the_mark(self):
        self.fail_until_stale()
        self.client.put(f"/api/designs/{self.item}", json={"name": "Renamed"})
        self.assertIn("stale_since", self.design())
        self.assertEqual(self.refresh(START + timedelta(minutes=92), error=None), 1)
        self.assertNotIn("stale_since", self.design())
        self.fail_until_stale(first=160)
        self.client.put(f"/api/designs/{self.item}", json={"source_refresh": {"enabled": False}})
        self.assertNotIn("stale_since", self.design())
        self.assertIsNone(self.design()["source_refresh_error"])

    def test_connecting_a_feed_retries_the_items_that_need_it(self):
        feed = b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
        answer = self.client.post(
            "/api/home-assistant/fill", json={"template_id": "agenda", "refresh": {"ics": True}}
        )
        self.assertEqual((answer.status_code, answer.json()["detail"]), (502, "No ICS feed is connected"))
        design = {**self.design(), "source_refresh": {"enabled": True, "ics": True}}
        _note_failure(design, IcsError("No ICS feed is connected"), timedelta(hours=1), START)
        (self.folder / "design.json").write_text(json.dumps(design))
        with patch("eink_studio.routes.sources.fetch_ics", return_value=feed):
            self.client.post("/api/sources/ics/connect", json={"url": "https://calendar.example/a.ics"})
        self.assertNotIn("source_refresh_attempt_at", self.design())

    def test_reason_is_the_message_without_the_status_code(self):
        metadata = {}
        _note_failure(metadata, HTTPException(502, "No answer"), timedelta(hours=1), START)
        self.assertEqual(metadata["source_refresh_error"], "No answer")


class ContentTests(unittest.TestCase):
    def live(self, template, refresh, answer, current=START):
        get = AsyncMock(return_value=answer)
        with tempfile.TemporaryDirectory() as folder, patch.object(ha_client, "_ha_api_get", get):
            values = asyncio.run(ha_client._live_values(_settings(folder), template, {}, refresh, current))
        return values, get

    def test_menu_from_a_calendar_puts_each_meal_on_its_day(self):
        events = [
            {"start": {"date": "2026-12-06"}, "end": {"date": "2026-12-08"}, "summary": "Leftovers"},
            {"start": {"date": "2026-12-09"}, "end": {"date": "2026-12-10"}, "summary": "Curry"},
            {
                "start": {"dateTime": datetime(2026, 12, 11, 18).astimezone().isoformat()},
                "end": {"dateTime": datetime(2026, 12, 11, 19).astimezone().isoformat()},
                "summary": "Pizza",
            },
            {"start": {"date": "2026-12-11"}, "end": {"date": "2026-12-12"}, "summary": "Salad"},
            {"start": {}, "summary": "No date"},
        ]
        values, get = self.live("weekly_menu", {"calendar_entity": "calendar.menu"}, events)
        self.assertEqual(
            values["days"].split("\n"), ["Leftovers", "—", "Curry", "—", "Pizza, Salad", "—", "—"]
        )
        window = get.await_args.args[2]
        self.assertEqual(datetime.fromisoformat(window["start"]), datetime(2026, 12, 7).astimezone())
        self.assertEqual(datetime.fromisoformat(window["end"]), datetime(2026, 12, 14).astimezone())

    def test_events_that_do_not_fit_are_counted(self):
        def events(count, summary):
            return [{"start": {"date": "2026-12-09"}, "summary": summary} for _ in range(count)]

        self.assertNotIn("more", ha_client._calendar_text(events(12, "Walk")))
        self.assertTrue(ha_client._calendar_text(events(15, "Walk")).endswith("\n+3 more"))
        long = ha_client._calendar_text(events(15, "x" * 120))
        self.assertLessEqual(len(long), 1000)  # more than that cannot be saved from the editor
        self.assertTrue(long.endswith(f"\n+{15 - (len(long.splitlines()) - 1)} more"))

    def test_agenda_says_how_many_events_are_missing(self):
        def drawn(lines, **options):
            with patch.object(templates, "_text", wraps=templates._text) as text:
                create_template("agenda", {"events": "\n".join(lines)}, **options)
            return [call.args[2] for call in text.call_args_list if str(call.args[2]).endswith(" more")]

        lines = [f"{hour:02}:00  Event" for hour in range(20)]
        self.assertEqual(drawn(lines[:9]), [])
        self.assertEqual(drawn(lines[:10]), ["+2 more"])
        self.assertEqual(drawn([*lines[:12], "+3 more"]), ["+7 more"])
        self.assertEqual(drawn([*lines[:2], "+3 more"]), ["+3 more"])
        self.assertEqual(drawn(lines[:11], portrait=True), [])
        self.assertEqual(len(drawn(["word " * 40] * 12)), 1)

    def test_feed_follows_the_chosen_period(self):
        feed = b"BEGIN:VCALENDAR\r\n" + b"".join(
            b"BEGIN:VEVENT\r\nUID:%d\r\nDTSTART:202612%02dT120000Z\r\nSUMMARY:Day %d\r\nEND:VEVENT\r\n"
            % (day, day, day)
            for day in range(9, 20)
        )
        feed += b"END:VCALENDAR\r\n"
        morning = datetime(2026, 12, 9, 6, tzinfo=timezone.utc).astimezone()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(ha_client, "load_ics_url", return_value="https://calendar.example/feed.ics"),
            patch.object(ha_client, "fetch_ics", return_value=feed),
        ):
            for show, count in (("today", 1), ("3 days", 3), ("week", 7), (None, 3)):
                values = asyncio.run(
                    ha_client._live_values(
                        _settings(folder), "agenda", {"show": show}, {"ics": True}, morning
                    )
                )
                self.assertEqual(len(values["events"].splitlines()), count, show)

    def test_weather_condition_is_drawn(self):
        def draw(condition):
            return create_template("weather_calendar", {"condition": condition}).tobytes()

        self.assertNotEqual(draw("rainy"), draw("sunny"))
        self.assertEqual(draw("partlycloudy"), draw("Partly cloudy"))
        self.assertEqual(draw("unavailable"), draw("unknown"))

    def test_stale_strip_at_every_size(self):
        for template in ("agenda", "weather_calendar", "weekly_menu", "reminders", "sensor", "energy"):
            for portrait in (False, True):
                for scale in (1, 4):
                    with self.subTest(template=template, portrait=portrait, scale=scale):
                        image = create_template(
                            template, {}, resolution=scale, portrait=portrait, stale_since=START.isoformat()
                        )
                        size = (300, 400) if portrait else (400, 300)
                        self.assertEqual(image.size, tuple(side * scale for side in size))
                        self.assertEqual(image.getpixel((0, image.height - 1)), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
