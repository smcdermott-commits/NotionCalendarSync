"""Offline tests for Notion property parsing and calendar scheduling."""

import unittest
from datetime import datetime, timedelta

from sync import build_event, get_date, get_relation, get_text, get_title, get_start_time, parse_days


class NotionPropertyTests(unittest.TestCase):
    """Check extraction from common Notion API property shapes."""

    def test_title_joins_fragments(self):
        self.assertEqual(
            get_title({"title": [{"plain_text": "Design "}, {"plain_text": "Review"}]}),
            "Design Review",
        )

    def test_empty_text_is_safe(self):
        self.assertEqual(get_title({"title": []}), "")
        self.assertEqual(get_text({"rich_text": []}), "")
        self.assertEqual(get_text(None), "")

    def test_relation_returns_first_page(self):
        self.assertEqual(get_relation({"relation": [{"id": "course-123"}]}), "course-123")
        self.assertIsNone(get_relation({"relation": []}))

    def test_date_returns_value_or_none(self):
        value = {"start": "2026-12-08"}
        self.assertEqual(get_date({"date": value}), value)
        self.assertIsNone(get_date({"date": None}))


class ScheduleParsingTests(unittest.TestCase):
    """Check weekday tokenization and day-specific schedule matching."""

    def test_two_character_day_codes(self):
        self.assertEqual(parse_days("MWTH"), ["M", "W", "TH"])
        self.assertEqual(parse_days("TFSU"), ["T", "F", "SU"])

    def test_matches_weekday_schedule(self):
        schedule = "MW 11:15 AM - 12:00 PM\nTH 9:35 AM - 10:50 AM"
        self.assertEqual(get_start_time(schedule, "2026-12-07"), "11:15 AM")
        self.assertEqual(get_start_time(schedule, "2026-12-10"), "9:35 AM")

    def test_non_meeting_day_returns_none(self):
        self.assertIsNone(get_start_time("MW 11:15 AM - 12:00 PM", "2026-12-08"))


class CalendarPayloadTests(unittest.TestCase):
    """Check Calendar payload timing and Notion deep links."""

    def test_date_only_uses_class_time_and_thirty_minute_duration(self):
        event = build_event(
            "Problem Set - Engineering", {"start": "2026-12-07"},
            "MW 11:15 AM - 12:00 PM", "https://notion.so/example",
        )
        start = datetime.fromisoformat(event["start"]["dateTime"])
        end = datetime.fromisoformat(event["end"]["dateTime"])
        self.assertEqual(start, datetime(2026, 12, 7, 11, 15))
        self.assertEqual(end - start, timedelta(minutes=30))
        self.assertIn("https://notion.so/example", event["description"])

    def test_non_meeting_day_defaults_to_ten_am(self):
        event = build_event(
            "Reading", {"start": "2026-12-08"},
            "MW 11:15 AM - 12:00 PM", "https://notion.so/example",
        )
        self.assertEqual(
            datetime.fromisoformat(event["start"]["dateTime"]),
            datetime(2026, 12, 8, 10, 0),
        )

    def test_explicit_time_range_takes_precedence(self):
        event = build_event(
            "Project Due",
            {"start": "2026-12-08T23:00:00-08:00",
             "end": "2026-12-08T23:30:00-08:00"},
            "MW 11:15 AM - 12:00 PM", "https://notion.so/example",
        )
        self.assertEqual(event["start"]["dateTime"], "2026-12-08T23:00:00-08:00")
        self.assertEqual(event["end"]["dateTime"], "2026-12-08T23:30:00-08:00")


if __name__ == "__main__":
    unittest.main()
