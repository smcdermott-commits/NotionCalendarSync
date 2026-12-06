"""Offline tests for the scheduling and event-building logic."""

import os
import unittest
from datetime import datetime
from unittest.mock import patch

from googleapiclient.errors import HttpError

import sync
from sync import (
    build_event,
    get_date,
    get_relation,
    get_start_time,
    get_text,
    get_title,
    parse_days,
)



class NotionPropertyTests(unittest.TestCase):
    """Check extraction of values from common Notion property shapes."""

    def test_title_joins_all_text_fragments(self):
        self.assertEqual(
            get_title({"title": [{"plain_text": "Lab "}, {"plain_text": "report"}]}),
            "Lab report",
        )

    def test_rich_text_joins_all_text_fragments(self):
        self.assertEqual(
            get_text({"rich_text": [{"plain_text": "Due "}, {"plain_text": "Friday"}]}),
            "Due Friday",
        )

    def test_empty_properties_are_handled(self):
        self.assertEqual(get_title(None), "")
        self.assertEqual(get_text({}), "")
        self.assertIsNone(get_date({"date": None}))
        self.assertIsNone(get_relation({"relation": []}))



class StaleCalendarEventTests(unittest.TestCase):
    """A deleted event should be reported to the sync so it can be recreated."""

    def test_update_returns_none_for_missing_calendar_event(self):
        class MissingEventResponse:
            status = 404
            reason = "Not Found"

        class Request:
            def execute(self):
                raise HttpError(MissingEventResponse(), b"event not found")

        class Events:
            def update(self, **_kwargs):
                return Request()

        class Calendar:
            def events(self):
                return Events()

        with patch.object(sync, "calendar", Calendar()):
            with patch.dict(os.environ, {"GOOGLE_CALENDAR_ID": "primary"}):
                result = sync.update_event(
                    "stale-id",
                    "Assignment",
                    {"start": "2026-08-13"},
                    "TH 9:35 AM - 10:50 AM",
                    "https://www.notion.so/example",
                )

        self.assertIsNone(result)

    def test_delete_returns_true_when_event_is_already_missing(self):
        class MissingEventResponse:
            status = 404
            reason = "Not Found"

        class Request:
            def execute(self):
                raise HttpError(MissingEventResponse(), b"event not found")

        class Events:
            def delete(self, **_kwargs):
                return Request()

        class Calendar:
            def events(self):
                return Events()

        with patch.object(sync, "calendar", Calendar()):
            with patch.dict(os.environ, {"GOOGLE_CALENDAR_ID": "primary"}):
                result = sync.delete_event("already-deleted-id")

        self.assertTrue(result)


class ScheduleParsingTests(unittest.TestCase):
    """Check that compact weekday schedules map to the right class time."""

    def test_parse_compact_weekdays(self):
        self.assertEqual(parse_days("MWF"), ["M", "W", "F"])
        self.assertEqual(parse_days("THSU"), ["TH", "SU"])

    def test_matches_thursday_schedule(self):
        schedule = "MW 11:15 AM - 12:00 PM\nTH 9:35 AM - 10:50 AM"
        self.assertEqual(get_start_time(schedule, "2026-08-13"), "9:35 AM")

    def test_infers_period_from_end_time(self):
        schedule = "MW 11:15 - 12:00 PM"
        self.assertEqual(get_start_time(schedule, "2026-08-12"), "11:15 AM")

    def test_infers_period_for_range_crossing_noon(self):
        schedule = "MW 11:15 - 1:00 PM"
        self.assertEqual(get_start_time(schedule, "2026-08-12"), "11:15 AM")

    def test_returns_none_when_course_does_not_meet(self):
        self.assertIsNone(get_start_time("MWF 10:00 AM - 10:50 AM", "2026-08-13"))


class CalendarEventTests(unittest.TestCase):
    """Check how Notion deadlines are translated into Calendar event payloads."""

    def test_date_only_deadline_uses_course_start_time(self):
        event = build_event(
            "Calculus problem set",
            {"start": "2026-08-13"},
            "TH 9:35 AM - 10:50 AM",
            "https://www.notion.so/example",
        )
        self.assertEqual(
            event["start"]["dateTime"],
            datetime(2026, 8, 13, 9, 35).isoformat(),
        )
        self.assertEqual(event["end"]["dateTime"], "2026-08-13T10:05:00")

    def test_date_only_deadline_uses_fallback_when_no_class(self):
        event = build_event(
            "Reading response",
            {"start": "2026-08-13"},
            "MWF 10:00 AM - 10:50 AM",
            "https://www.notion.so/example",
        )
        self.assertEqual(event["start"]["dateTime"], "2026-08-13T10:00:00")

    def test_explicit_start_and_end_take_priority(self):
        event = build_event(
            "Lab report",
            {
                "start": "2026-08-13T18:00:00-07:00",
                "end": "2026-08-13T19:30:00-07:00",
            },
            "TH 9:35 AM - 10:50 AM",
            "https://www.notion.so/example",
        )
        self.assertEqual(event["start"]["dateTime"], "2026-08-13T18:00:00-07:00")
        self.assertEqual(event["end"]["dateTime"], "2026-08-13T19:30:00-07:00")

    def test_event_without_explicit_end_defaults_to_thirty_minutes(self):
        event = build_event(
            "Quiz",
            {"start": "2026-08-13T18:00:00-07:00"},
            "",
            "https://www.notion.so/example",
        )
        self.assertEqual(event["end"]["dateTime"], "2026-08-13T18:30:00-07:00")


if __name__ == "__main__":
    unittest.main()
