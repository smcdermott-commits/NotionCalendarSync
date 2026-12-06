"""Synchronize Notion coursework deadlines with Google Calendar.

The script treats Notion as the source of truth:
- New assignments create calendar events.
- Existing assignments update their linked events.
- Completed assignments remove their linked events.

Credentials are loaded at runtime so importing this module is safe for tests.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from notion_client import Client

LOGGER = logging.getLogger(__name__)

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar"]
CALENDAR_TIME_ZONE = "America/Los_Angeles"
DEFAULT_START_TIME = "10:00 AM"
DEFAULT_EVENT_MINUTES = 30

DAY_CODES = {
    "Monday": "M",
    "Tuesday": "T",
    "Wednesday": "W",
    "Thursday": "TH",
    "Friday": "F",
    "Saturday": "S",
    "Sunday": "SU",
}


def load_configuration() -> dict[str, str]:
    """Load environment variables and validate the settings required to sync."""
    load_dotenv()
    required = (
        "NOTION_TOKEN",
        "DEADLINES_DATABASE_ID",
        "GOOGLE_CALENDAR_ID",
    )
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    token_path = Path(os.getenv("GOOGLE_TOKEN_FILE", "token.json"))
    if not token_path.is_file():
        raise FileNotFoundError(
            f"Google OAuth token not found at {token_path}. "
            "See README.md for setup instructions."
        )

    return {
        "notion_token": os.environ["NOTION_TOKEN"],
        "deadlines_database_id": os.environ["DEADLINES_DATABASE_ID"],
        "calendar_id": os.environ["GOOGLE_CALENDAR_ID"],
        "token_path": str(token_path),
    }


def create_clients(config: dict[str, str]) -> tuple[Client, Any]:
    """Create authenticated Notion and Google Calendar API clients."""
    notion = Client(auth=config["notion_token"])
    credentials = Credentials.from_authorized_user_file(
        config["token_path"], CALENDAR_SCOPES
    )
    calendar = build("calendar", "v3", credentials=credentials)
    return notion, calendar


def get_title(prop: dict[str, Any] | None) -> str:
    """Return the plain-text value of a Notion title property."""
    if not prop:
        return ""
    return "".join(item.get("plain_text", "") for item in prop.get("title", []))


def get_text(prop: dict[str, Any] | None) -> str:
    """Return the plain-text value of a Notion rich-text property."""
    if not prop:
        return ""
    return "".join(item.get("plain_text", "") for item in prop.get("rich_text", []))


def get_date(prop: dict[str, Any] | None) -> dict[str, str] | None:
    """Return a Notion date value, or None when the property is empty."""
    if not prop:
        return None
    return prop.get("date")


def get_relation(prop: dict[str, Any] | None) -> str | None:
    """Return the first related page ID from a Notion relation property."""
    if not prop:
        return None
    relations = prop.get("relation", [])
    return relations[0]["id"] if relations else None


def get_course(notion: Client, course_id: str) -> tuple[str, str]:
    """Fetch a related course page and return its name and meeting schedule."""
    page = notion.pages.retrieve(course_id)
    properties = page["properties"]
    return (
        get_title(properties.get("Name")),
        get_text(properties.get("Time")),
    )


def parse_days(days: str) -> list[str]:
    """Split compact weekday codes (for example, MWF or TH) into day tokens."""
    result: list[str] = []
    index = 0

    while index < len(days):
        if days.startswith(("TH", "SU"), index):
            result.append(days[index : index + 2])
            index += 2
        else:
            result.append(days[index])
            index += 1

    return result


def get_start_time(schedule: str, date: str) -> str | None:
    """Find the course start time for the weekday on which an assignment is due.

    Schedule lines use a compact format such as 'MWF 11:15 AM - 12:00 PM'.
    If the start time omits AM/PM, the period is inferred from the end time.
    """
    weekday = datetime.strptime(date, "%Y-%m-%d").strftime("%A")
    day_code = DAY_CODES[weekday]

    for line in schedule.splitlines():
        line = line.strip()
        if not line:
            continue

        parts = line.split(maxsplit=1)
        if len(parts) != 2 or day_code not in parse_days(parts[0]):
            continue

        time_parts = parts[1].split("-", maxsplit=1)
        if len(time_parts) != 2:
            continue

        start, end = (part.strip() for part in time_parts)
        start_upper, end_upper = start.upper(), end.upper()

        if "AM" in start_upper:
            period = "AM"
        elif "PM" in start_upper:
            period = "PM"
        elif "AM" in end_upper:
            period = "AM"
        elif "PM" in end_upper:
            period = "PM"
        else:
            continue

        if "AM" not in start_upper and "PM" not in start_upper:
            start = f"{start} {period}"
        return start

    return None


def build_event(
    title: str,
    deadline: dict[str, str],
    schedule: str,
    notion_url: str,
) -> dict[str, Any]:
    """Build a Google Calendar event using an explicit deadline or class time.

    Explicit Notion times take priority. Date-only deadlines use the matching
    course meeting time, falling back to 10:00 AM when the course does not meet
    that day. Events without an explicit end time last 30 minutes.
    """
    start_value = deadline["start"]
    end_value = deadline.get("end")

    if "T" in start_value:
        start_dt = datetime.fromisoformat(start_value)
        if end_value and "T" in end_value:
            end_dt = datetime.fromisoformat(end_value)
        else:
            end_dt = start_dt + timedelta(minutes=DEFAULT_EVENT_MINUTES)
    else:
        start_time = get_start_time(schedule, start_value) or DEFAULT_START_TIME
        time_format = (
            "%Y-%m-%d %I:%M %p" if ":" in start_time else "%Y-%m-%d %I %p"
        )
        start_dt = datetime.strptime(f"{start_value} {start_time}", time_format)
        end_dt = start_dt + timedelta(minutes=DEFAULT_EVENT_MINUTES)

    return {
        "summary": title,
        "description": f"Open assignment in Notion:\n{notion_url}",
        "start": {
            "dateTime": start_dt.isoformat(),
            "timeZone": CALENDAR_TIME_ZONE,
        },
        "end": {
            "dateTime": end_dt.isoformat(),
            "timeZone": CALENDAR_TIME_ZONE,
        },
    }


def create_event(
    calendar: Any,
    calendar_id: str,
    title: str,
    deadline: dict[str, str],
    schedule: str,
    notion_url: str,
) -> str:
    """Create a calendar event, verify it can be retrieved, and return its ID."""
    event = build_event(title, deadline, schedule, notion_url)
    created = (
        calendar.events()
        .insert(calendarId=calendar_id, body=event)
        .execute()
    )
    # Verify the event exists before saving its ID back to Notion.
    calendar.events().get(
        calendarId=calendar_id, eventId=created["id"]
    ).execute()
    LOGGER.info("Created calendar event: %s", title)
    return created["id"]


def update_event(
    calendar: Any,
    calendar_id: str,
    event_id: str,
    title: str,
    deadline: dict[str, str],
    schedule: str,
    notion_url: str,
) -> str:
    """Update an existing calendar event and return its event ID."""
    event = build_event(title, deadline, schedule, notion_url)
    updated = (
        calendar.events()
        .update(calendarId=calendar_id, eventId=event_id, body=event)
        .execute()
    )
    return updated["id"]


def delete_event(calendar: Any, calendar_id: str, event_id: str) -> bool:
    """Delete a calendar event; return False if Google rejects the deletion."""
    try:
        calendar.events().delete(
            calendarId=calendar_id, eventId=event_id
        ).execute()
        return True
    except Exception:
        LOGGER.exception("Could not delete Google Calendar event %s", event_id)
        return False


def get_assignments(notion: Client, database_id: str) -> list[dict[str, Any]]:
    """Retrieve every assignment from the configured Notion database.

    Notion paginates database queries. Follow each cursor so larger coursework
    databases are not silently cut off after the first page.
    """
    database = notion.databases.retrieve(database_id=database_id)
    data_source_id = database["data_sources"][0]["id"]
    assignments: list[dict[str, Any]] = []
    cursor = None

    while True:
        response = notion.data_sources.query(
            data_source_id=data_source_id,
            start_cursor=cursor,
        )
        assignments.extend(response["results"])
        if not response.get("has_more"):
            break
        cursor = response.get("next_cursor")
        if not cursor:
            break

    return assignments


def sync_assignments(
    notion: Client,
    calendar: Any,
    assignments: list[dict[str, Any]],
    calendar_id: str,
) -> None:
    """Create, update, or remove calendar events to match Notion assignments."""
    for assignment in assignments:
        properties = assignment["properties"]
        name = get_title(properties.get("Name"))
        status_property = properties.get("Status", {}).get("status") or {}
        status = status_property.get("name", "")
        event_id = get_text(properties.get("Google Event ID"))
        notion_url = assignment["url"]

        LOGGER.info("Processing: %s", name)

        if status == "Done":
            if event_id and delete_event(calendar, calendar_id, event_id):
                notion.pages.update(
                    page_id=assignment["id"],
                    properties={"Google Event ID": {"rich_text": []}},
                )
                LOGGER.info("Removed completed assignment: %s", name)
            continue

        deadline = get_date(properties.get("Deadline"))
        if not deadline:
            LOGGER.info("Skipping %s: no deadline is set", name)
            continue

        course_id = get_relation(properties.get("Course"))
        if not course_id:
            LOGGER.info("Skipping %s: no course is linked", name)
            continue

        course_name, course_schedule = get_course(notion, course_id)
        title = f"{name} - {course_name}"

        if event_id:
            update_event(
                calendar,
                calendar_id,
                event_id,
                title,
                deadline,
                course_schedule,
                notion_url,
            )
            LOGGER.info("Updated: %s", title)
            continue

        new_event_id = create_event(
            calendar,
            calendar_id,
            title,
            deadline,
            course_schedule,
            notion_url,
        )
        notion.pages.update(
            page_id=assignment["id"],
            properties={
                "Google Event ID": {
                    "rich_text": [{"text": {"content": new_event_id}}]
                }
            },
        )
        LOGGER.info("Added: %s", title)


def main() -> None:
    """Run one synchronization cycle."""
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    config = load_configuration()
    notion, calendar = create_clients(config)
    assignments = get_assignments(notion, config["deadlines_database_id"])
    LOGGER.info("Found %d assignment(s) to check", len(assignments))
    sync_assignments(notion, calendar, assignments, config["calendar_id"])
    LOGGER.info("Notion-to-Calendar sync finished")


if __name__ == "__main__":
    main()
