"""Synchronize Notion coursework deadlines with Google Calendar.

Scheduling helpers are import-safe and can be tested without API access.
The external synchronization starts only when this file is run as a script.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Any

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError
from googleapiclient.discovery import build
from notion_client import Client

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/calendar"]
TIME_ZONE = "America/Los_Angeles"
DEFAULT_START_TIME = "10:00 AM"
DEFAULT_EVENT_MINUTES = 30
DAY_CODES = {
    "Monday": "M", "Tuesday": "T", "Wednesday": "W",
    "Thursday": "TH", "Friday": "F", "Saturday": "S", "Sunday": "SU",
}

# Clients are initialized by main(), never as an import side effect.
notion: Client | None = None
calendar: Any = None


def get_title(prop: dict[str, Any] | None) -> str:
    """Extract all plain-text fragments from a Notion title property."""
    if not prop:
        return ""
    return "".join(item.get("plain_text", "") for item in prop.get("title", []))


def get_text(prop: dict[str, Any] | None) -> str:
    """Extract all plain-text fragments from a Notion rich-text property."""
    if not prop:
        return ""
    return "".join(item.get("plain_text", "") for item in prop.get("rich_text", []))


def get_date(prop: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a Notion date value, or None when the property is empty."""
    return prop.get("date") if prop else None


def get_relation(prop: dict[str, Any] | None) -> str | None:
    """Return the first related page ID from a Notion relation property."""
    if not prop:
        return None
    relations = prop.get("relation", [])
    return relations[0].get("id") if relations else None


def parse_days(days: str) -> list[str]:
    """Split compact weekday codes such as MWTH into individual day tokens."""
    result: list[str] = []
    index = 0
    while index < len(days):
        if days.startswith(("TH", "SU"), index):
            result.append(days[index:index + 2])
            index += 2
        else:
            result.append(days[index])
            index += 1
    return result


def get_start_time(schedule: str, date: str) -> str | None:
    """Find the course start time for the weekday containing the given date."""
    weekday = datetime.strptime(date, "%Y-%m-%d").strftime("%A")
    day_code = DAY_CODES[weekday]

    for line in schedule.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2 or day_code not in parse_days(parts[0]):
            continue

        start, separator, end = parts[1].partition("-")
        if not separator:
            continue
        start, end = start.strip(), end.strip()

        start_upper, end_upper = start.upper(), end.upper()
        if "AM" in start_upper:
            period = "AM"
        elif "PM" in start_upper:
            period = "PM"
        elif "AM" in end_upper or "PM" in end_upper:
            end_period = "AM" if "AM" in end_upper else "PM"
            start_hour = int(start.split(":", maxsplit=1)[0])
            end_hour = int(end.split(":", maxsplit=1)[0].split()[0])
            # Infer the start period when a range crosses noon or midnight.
            crosses_meridiem = start_hour > end_hour and start_hour != 12
            reaches_twelve = end_hour == 12 and start_hour < 12
            if crosses_meridiem or reaches_twelve:
                period = "AM" if end_period == "PM" else "PM"
            else:
                period = end_period
        else:
            continue

        if "AM" not in start_upper and "PM" not in start_upper:
            start = f"{start} {period}"
        return start
    return None


def build_event(
    title: str,
    deadline: dict[str, Any],
    schedule: str,
    notion_url: str,
) -> dict[str, Any]:
    """Build a Calendar event payload using explicit or course-derived timing.

    A date-only deadline uses the matching course start time, or 10:00 AM if
    the course does not meet that day. Such events default to 30 minutes.
    Explicit Notion start/end times take precedence over the course schedule.
    """
    start = deadline["start"]
    end = deadline.get("end")

    if "T" in start:
        start_dt = datetime.fromisoformat(start)
        end_dt = (
            datetime.fromisoformat(end)
            if end and "T" in end
            else start_dt + timedelta(minutes=DEFAULT_EVENT_MINUTES)
        )
    else:
        start_time = get_start_time(schedule, start) or DEFAULT_START_TIME
        fmt = "%Y-%m-%d %I:%M %p" if ":" in start_time else "%Y-%m-%d %I %p"
        start_dt = datetime.strptime(f"{start} {start_time}", fmt)
        end_dt = start_dt + timedelta(minutes=DEFAULT_EVENT_MINUTES)

    return {
        "summary": title,
        "description": f"Open assignment in Notion:\n{notion_url}",
        "start": {"dateTime": start_dt.isoformat(), "timeZone": TIME_ZONE},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": TIME_ZONE},
    }


def get_course(course_id: str) -> tuple[str, str]:
    """Retrieve a course's name and weekly meeting schedule from Notion."""
    if notion is None:
        raise RuntimeError("Notion client has not been initialized.")
    page = notion.pages.retrieve(course_id)
    properties = page["properties"]
    return get_title(properties["Name"]), get_text(properties["Time"])


def create_event(title: str, deadline: dict[str, Any], schedule: str, notion_url: str) -> str:
    """Create and verify a Calendar event, returning its Google event ID."""
    if calendar is None:
        raise RuntimeError("Google Calendar client has not been initialized.")
    event = build_event(title, deadline, schedule, notion_url)
    created = calendar.events().insert(
        calendarId=os.environ["GOOGLE_CALENDAR_ID"], body=event
    ).execute()
    calendar.events().get(
        calendarId=os.environ["GOOGLE_CALENDAR_ID"], eventId=created["id"]
    ).execute()
    print(f"Created calendar event: {title} ({created['id']})")
    return created["id"]


def is_forbidden_event(error: HttpError) -> bool:
    """Return True for an event-level 403, not a rate limit or scope problem."""
    details = error.error_details
    return (
        error.resp.status == 403
        and isinstance(details, list)
        and any(
            isinstance(item, dict) and item.get("reason") == "forbidden"
            for item in details
        )
    )


def event_is_deleted(event_id: str) -> bool:
    """Return True only when Google confirms the event is gone or cancelled."""
    try:
        event = calendar.events().get(
            calendarId=os.environ["GOOGLE_CALENDAR_ID"], eventId=event_id
        ).execute()
    except HttpError as error:
        if error.resp.status in (404, 410):
            return True
        if is_forbidden_event(error):
            return False
        raise
    return event.get("status") == "cancelled"


def update_event(
    event_id: str, title: str, deadline: dict[str, Any],
    schedule: str, notion_url: str,
) -> str | None:
    """Update an event, or return None when its saved ID no longer exists."""
    if calendar is None:
        raise RuntimeError("Google Calendar client has not been initialized.")
    try:
        updated = calendar.events().update(
            calendarId=os.environ["GOOGLE_CALENDAR_ID"],
            eventId=event_id,
            body=build_event(title, deadline, schedule, notion_url),
        ).execute()
        return updated["id"]
    except HttpError as error:
        # Google can answer 403 for an event it will not let us edit. Recreate it
        # only if it is confirmed deleted, so a live event is never duplicated.
        if error.resp.status in (404, 410) or (
            is_forbidden_event(error) and event_is_deleted(event_id)
        ):
            # The Notion reference may outlive an event deleted directly in
            # Google Calendar. Let the caller create a replacement and relink it.
            print(f"Calendar event {event_id} no longer exists; it will be recreated.")
            return None
        raise


def delete_event(event_id: str) -> bool:
    """Delete a linked Calendar event; return False if the API call fails."""
    if calendar is None:
        raise RuntimeError("Google Calendar client has not been initialized.")
    try:
        calendar.events().delete(
            calendarId=os.environ["GOOGLE_CALENDAR_ID"], eventId=event_id
        ).execute()
        return True
    except HttpError as error:
        if error.resp.status in (404, 410):
            # The desired end state is already true: the event is absent.
            print(f"Calendar event {event_id} was already deleted.")
            return True
        print(f"Could not delete calendar event {event_id}: {error}")
        return False
    except Exception as error:
        print(f"Could not delete calendar event {event_id}: {error}")
        return False


def sync_assignments() -> None:
    """Create, update, or remove Calendar events for Notion assignments."""
    if notion is None:
        raise RuntimeError("Notion client has not been initialized.")

    database = notion.databases.retrieve(
        database_id=os.environ["DEADLINES_DATABASE_ID"]
    )
    data_source_id = database["data_sources"][0]["id"]
    assignments: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = notion.data_sources.query(
            data_source_id=data_source_id,
            start_cursor=cursor,
        )
        assignments.extend(page["results"])
        if not page.get("has_more"):
            break
        cursor = page.get("next_cursor")
        if not cursor:
            break

    refused: list[str] = []
    for assignment in assignments:
        properties = assignment["properties"]
        name = get_title(properties["Name"])
        status = properties["Status"]["status"]["name"]
        event_id = get_text(properties["Google Event ID"])
        notion_url = assignment["url"]
        print(f"\nProcessing: {name} [{status}]")

        # Completed work is removed from Calendar; retain the ID if deletion fails.
        if status == "Done":
            if event_id and delete_event(event_id):
                notion.pages.update(
                    page_id=assignment["id"],
                    properties={"Google Event ID": {"rich_text": []}},
                )
                print(f"Removed completed assignment: {name}")
            continue

        deadline = get_date(properties["Deadline"])
        if deadline is None:
            print(f"Skipping {name}: no deadline is set.")
            continue

        course_id = get_relation(properties["Course"])
        if not course_id:
            print(f"Skipping {name}: no course is linked.")
            continue

        course_name, course_schedule = get_course(course_id)
        title = f"{name} - {course_name}"

        if event_id:
            try:
                updated_id = update_event(
                    event_id, title, deadline, course_schedule, notion_url
                )
            except HttpError as error:
                if not is_forbidden_event(error):
                    raise
                # One uneditable event must not block the other assignments.
                print(f"Could not update {title}: Google refused event {event_id}.")
                refused.append(f"{title} ({notion_url})")
                continue
            if updated_id:
                print(f"Updated: {title}")
                continue

            # Repair stale Notion links instead of aborting the whole sync.
            new_event_id = create_event(
                title, deadline, course_schedule, notion_url
            )
            notion.pages.update(
                page_id=assignment["id"],
                properties={
                    "Google Event ID": {
                        "rich_text": [{"text": {"content": new_event_id}}]
                    }
                },
            )
            print(f"Recreated missing Calendar event: {title}")
            continue

        new_event_id = create_event(title, deadline, course_schedule, notion_url)
        notion.pages.update(
            page_id=assignment["id"],
            properties={
                "Google Event ID": {
                    "rich_text": [{"text": {"content": new_event_id}}]
                }
            },
        )
        print(f"Linked new event to Notion: {title}")

    # Finish the sync first, then fail the run so the problem stays visible.
    if refused:
        raise RuntimeError(
            "Google Calendar refused updates for: " + "; ".join(refused)
        )


def main() -> None:
    """Validate configuration, initialize API clients, and run the sync."""
    global notion, calendar

    required = ("NOTION_TOKEN", "DEADLINES_DATABASE_ID", "GOOGLE_CALENDAR_ID")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError("Missing environment variables: " + ", ".join(missing))
    if not os.path.exists("token.json"):
        raise FileNotFoundError(
            "token.json was not found. See README.md for Google OAuth setup."
        )

    notion = Client(auth=os.environ["NOTION_TOKEN"])
    credentials = Credentials.from_authorized_user_file("token.json", SCOPES)
    calendar = build("calendar", "v3", credentials=credentials)

    print("Starting Notion to Google Calendar sync")
    sync_assignments()
    print("Sync complete.")


if __name__ == "__main__":
    main()
