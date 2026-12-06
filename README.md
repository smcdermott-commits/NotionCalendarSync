# Notion → Google Calendar Sync

[![Notion Calendar Sync](https://github.com/smcdermott-commits/NotionCalendarSync/actions/workflows/notion-sync.yml/badge.svg)](https://github.com/smcdermott-commits/NotionCalendarSync/actions/workflows/notion-sync.yml)
![Python](https://img.shields.io/badge/Python-3.12%2B-blue)

[![Python Tests](https://github.com/smcdermott-commits/NotionCalendarSync/actions/workflows/tests.yml/badge.svg)](https://github.com/smcdermott-commits/NotionCalendarSync/actions/workflows/tests.yml)

I built this because I wanted the deadlines in my Notion coursework tracker to appear in the Google Calendar I use to plan my week—without copying each assignment by hand. The script connects the two services, keeps existing events up to date, and removes them when I mark work complete.

It is written in Python using the Notion and Google Calendar APIs. GitHub Actions runs it on a schedule, so syncing does not depend on my laptop being online.

I built this to make Notion the source of truth for coursework while keeping my calendar up to date automatically. The goal is to avoid duplicate reminders, account for different class meeting times across the week, and remove events as soon as an assignment is marked complete.

## At a glance

- **Creates events:** New Notion assignments become Google Calendar events.
- **Updates events:** Changes to an assignment's title, deadline, or course update its existing event.
- **Schedules intelligently:** Date-only deadlines use the relevant course meeting time for that weekday.
- **Respects explicit deadlines:** A time entered in Notion takes priority over the course schedule.
- **Cleans up completed work:** Marking an assignment Done deletes its linked event and clears the stored event ID.
- **Repairs stale links:** If an event was deleted directly in Google Calendar, the next sync recreates it and saves the replacement ID.
- **Runs automatically:** GitHub Actions runs every two hours, with a manual trigger for testing.

## Architecture

Each assignment stores its Google Calendar event ID in a Notion property. This ID links the two services and makes repeated syncs idempotent: an existing event is updated instead of recreated.

```mermaid
flowchart TD
    A[Scheduled GitHub Actions run] --> B[Query Notion deadlines]
    B --> C{Assignment complete?}
    C -->|Yes| D[Delete linked Calendar event]
    D --> E[Clear event ID in Notion]
    C -->|No| F{Deadline and course available?}
    F -->|No| G[Skip incomplete assignment]
    F -->|Yes| H[Read course schedule]
    H --> I[Resolve deadline date and time]
    I --> J{Event ID exists?}
    J -->|Yes| K[Update existing event]
    J -->|No| L[Create Calendar event]
    L --> M[Save event ID in Notion]
    E --> N[Continue to next assignment]
    G --> N
    K --> N
    M --> N
    N --> O[Sync complete]
```

## Scheduling rules

| Notion deadline | Calendar event time |
| --- | --- |
| Date with an explicit time | Uses the time stored in Notion |
| Date only, course meets that day | Uses that day's course start time |
| Date only, course does not meet | Defaults to 10:00 AM |
| No deadline or no linked course | Assignment is skipped |

Date-only events use a 30-minute default duration. An explicit Notion date range keeps its supplied start and end times.

## Notion database setup

The integration expects two databases. Property names and types must match the tables below.

### Deadlines database

| Property | Type | Purpose |
| --- | --- | --- |
| Name | Title | Assignment name |
| Status | Status | Set to Done when completed |
| Deadline | Date | Due date; may include a time |
| Course | Relation | Links to a course page |
| Google Event ID | Rich text | Stores the matching Calendar event ID |

Assignments need a linked course and a deadline to be scheduled.

![Example coursework deadlines database](https://github.com/user-attachments/assets/fc2cc274-2013-40f3-8320-cd96cd398dab)

### Courses database

| Property | Type | Purpose |
| --- | --- | --- |
| Name | Title | Course name |
| Time | Rich text | Weekly meeting schedule |

Enter one meeting pattern per line. Use compact weekday codes followed by a time range:

```text
MW 11:15 AM - 12:00 PM
TH 9:35 AM - 10:50 AM
```

Supported day codes: M, T, W, TH, F, S, SU.

![Example course schedule properties](https://github.com/user-attachments/assets/bdc9efb4-152a-40f8-8bd2-c7ce61cb1518)

Some courses meet at different times on different days. The scheduler parses the weekday of each date-only deadline and selects the matching line.

![Example of a day-specific course schedule](https://github.com/user-attachments/assets/2a59ef62-b2ea-4791-a05d-a5664b12471f)

## Run locally

### 1. Requirements

- Python 3.11 or newer
- A Notion integration with access to both databases
- A Google Cloud project with the Google Calendar API enabled

### 2. Install

```bash
git clone https://github.com/smcdermott-commits/NotionCalendarSync.git
cd NotionCalendarSync

python -m venv .venv
# Windows
.venv\\Scripts\\activate
# macOS / Linux
source .venv/bin/activate

python -m pip install -r requirements.txt
```

### 3. Configure Notion

Create a Notion integration, copy its secret, and share both databases with the integration.

Copy .env.example to .env and fill in your values:

```dotenv
NOTION_TOKEN=your_notion_integration_token
DEADLINES_DATABASE_ID=your_deadlines_database_id
GOOGLE_CALENDAR_ID=primary
```

### 4. Configure Google Calendar

In Google Cloud Console:

1. Create or select a project.
2. Enable the Google Calendar API.
3. Configure the OAuth consent screen.
4. Create an OAuth client ID for a Desktop application.
5. Download the client file as credentials.json in the project root.

Run the one-time authorization helper to create token.json:

```bash
python scripts/authorize_google.py
```

Keep credentials.json and token.json private. Both are excluded from version control.

### 5. Run the sync

```bash
python sync.py
```

The script reports which assignments are created, updated, skipped, or removed. Importing sync.py does not start API requests; synchronization runs only when the script is executed directly.

## GitHub Actions deployment

The workflow in .github/workflows/notion-sync.yml runs every two hours and can also be started manually from the repository's **Actions** tab.

Add these repository Actions secrets:

| Secret | Value |
| --- | --- |
| NOTION_TOKEN | Notion integration token |
| DEADLINES_DATABASE_ID | Deadlines database ID |
| GOOGLE_CALENDAR_ID | Calendar ID, often primary |
| GOOGLE_TOKEN_JSON | Contents of the authorized token.json |

The workflow passes the Notion and Calendar settings as environment variables and writes the authorized-user token to the temporary runner for the duration of the job. Never commit real credentials or paste them into issues, logs, or screenshots.

## A small but useful engineering challenge

The interesting part was not simply creating calendar events. The two services need to stay consistent across repeated runs, even when assignments change, course schedules differ by weekday, or someone deletes an event outside the sync. I used the Notion-stored event ID as the link between systems, separated the scheduling rules so they could be tested offline, and added recovery for stale event references.

## Tests

Run the offline unit tests:

```bash
python -m unittest discover -s tests -v
```

The suite covers Notion property parsing, weekday-code parsing, schedule matching, event-time construction, and recovery from stale Calendar event IDs. Tests do not require live API credentials. The test workflow also runs automatically on pushes and pull requests.

## Repository layout

```text
NotionCalendarSync/
├── .github/workflows/notion-sync.yml  # Scheduled and manual automation
├── scripts/authorize_google.py       # One-time local OAuth setup
├── tests/test_sync.py                # Offline unit tests
├── .env.example                      # Local configuration template
├── DEVELOPMENT.md                    # Engineering decisions and iteration log
├── README.md
├── requirements.txt
└── sync.py                           # Sync orchestration and scheduling logic
```

## Design decisions

The event ID stored on each Notion assignment is the durable link between the two services. Keeping scheduling helpers separate from API initialization allows the date and time rules to be tested independently, without network access or real credentials.

See [DEVELOPMENT.md](DEVELOPMENT.md) for the project's iteration history and design rationale.
