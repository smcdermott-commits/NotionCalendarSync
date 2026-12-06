# Notion Calendar Sync

**A small automation that keeps coursework deadlines visible where I plan my day.**

I use Notion to manage assignments and Google Calendar to see what is coming up. This project connects the two: it reads deadlines from a Notion database and creates or updates matching Google Calendar events. When I mark an assignment as **Done**, its calendar event is removed during the next sync.

The script runs locally or on a schedule through GitHub Actions, so my calendar can stay current without leaving my laptop running.

## What it does

- **Creates events** for assignments that have a deadline and a linked course.
- **Keeps existing events current** when an assignment's name, deadline, or course changes.
- **Uses the course schedule** to choose a sensible event time when a deadline has no explicit time.
- **Understands day-specific schedules**, such as MW 11:15 AM - 12:00 PM and TH 9:35 AM - 10:50 AM.
- **Prioritizes explicit deadline times** entered in Notion over the normal class schedule.
- **Avoids duplicates** by saving each Google Calendar event ID back to its Notion assignment.
- **Cleans up completed work** by deleting the linked calendar event and clearing its saved ID.
- **Runs automatically** every two hours through GitHub Actions, with a manual run option.

For date-only deadlines, the event is scheduled at the course's start time on that weekday. If the course does not meet that day, the script uses a 10:00 AM fallback. Events default to 30 minutes unless an explicit start and end time are provided.

## How the sync works

\`\`\`mermaid
flowchart TD
    A[GitHub Actions or local run] --> B[Read assignments from Notion]
    B --> C{Assignment status is Done?}
    C -->|Yes| D[Delete linked Calendar event]
    D --> E[Clear event ID in Notion]
    C -->|No| F{Deadline and course available?}
    F -->|No| G[Skip assignment]
    F -->|Yes| H[Choose event time]
    H --> I{Event ID already saved?}
    I -->|Yes| J[Update existing event]
    I -->|No| K[Create new event]
    K --> L[Save new event ID in Notion]
    E --> M[Continue to next assignment]
    G --> M
    J --> M
    L --> M
\`\`\`

## Notion database setup

The integration expects a **Deadlines** database with these properties:

| Property | Notion type | Purpose |
| --- | --- | --- |
| Name | Title | Assignment name |
| Status | Status | An assignment with the status Done is removed from Calendar |
| Deadline | Date | Due date, optionally with a start and end time |
| Course | Relation | Links the assignment to a course page |
| Google Event ID | Rich text | Stores the matching Calendar event ID |

Each related course page needs:

| Property | Notion type | Purpose |
| --- | --- | --- |
| Name | Title | Course name, added to the event title |
| Time | Rich text | Meeting schedule used when a deadline has no explicit time |

Course schedules can contain one or more lines. Put the weekday codes first, followed by the meeting time:

\`\`\`text
MW 11:15 AM - 12:00 PM
TH 9:35 AM - 10:50 AM
\`\`\`

The parser recognizes single-letter weekday codes plus TH (Thursday) and SU (Sunday). Share both databases with the Notion integration and make sure the integration can read and update assignment pages.

## Run it locally

### 1. Install dependencies

Python 3.10 or newer is recommended.

\`\`\`bash
git clone https://github.com/smcdermott-commits/NotionCalendarSync.git
cd NotionCalendarSync

python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
\`\`\`

### 2. Configure Notion

Create a Notion integration, give it access to the Deadlines and Courses databases, and copy its internal integration token.

Copy .env.example to .env and fill in the values:

\`\`\`env
NOTION_TOKEN=your_notion_integration_token
DEADLINES_DATABASE_ID=your_deadlines_database_id
GOOGLE_CALENDAR_ID=primary
\`\`\`

### 3. Configure Google Calendar access

Create a Google OAuth desktop-app credential with the Calendar API enabled. Complete the OAuth flow once and save the resulting authorized-user token as token.json in the project root.

The scheduled workflow uses the contents of this token file through the GOOGLE_TOKEN_JSON GitHub Actions secret. Keep both credentials.json and token.json private; they are excluded from version control.

### 4. Run a sync

\`\`\`bash
python sync.py
\`\`\`

On Windows, you can also run run_sync.bat.

## Run automatically with GitHub Actions

The workflow in .github/workflows/notion-sync.yml runs every two hours and can also be started manually from the **Actions** tab.

Add these repository Actions secrets:

| Secret | Value |
| --- | --- |
| NOTION_TOKEN | Notion integration token |
| DEADLINES_DATABASE_ID | ID of the Deadlines database |
| GOOGLE_CALENDAR_ID | Calendar ID (often primary) |
| GOOGLE_TOKEN_JSON | Full contents of the authorized-user token.json file |

The workflow writes the token to the temporary runner only for the duration of the job. Never paste credentials into source files or commit them to the repository.

## Project structure

\`\`\`text
.
├── .github/
│   └── workflows/
│       └── notion-sync.yml   # Scheduled and manual automation
├── images/                   # Screenshots of the Notion setup
├── tests/
│   └── test_sync.py          # Offline tests for scheduling logic
├── .env.example              # Configuration template (no real secrets)
├── DEVELOPMENT.md            # Notes on design decisions and iterations
├── requirements.txt
├── run_sync.bat              # Windows convenience launcher
└── sync.py                   # Notion ↔ Google Calendar sync
\`\`\`

## Design notes

I kept the project intentionally lightweight: one Python entry point, the official Notion and Google API clients, and GitHub Actions for scheduled execution. Scheduling rules are separated into small functions so they can be tested without connecting to either service.

The sync is designed around the event ID stored on each Notion assignment. That ID is the link between the two systems and lets later runs update or delete the correct event instead of creating a new one each time.

## Screenshots

A look at the Notion databases and the resulting calendar view:

![Notion deadlines database](images/Screenshot%202026-08-13%20130310-1.png)

![Course schedule setup](images/Screenshot%202026-08-13%20134220-1.png)

![Day-specific course schedule](images/Screenshot%202026-08-13%20155400-1.png)

![Calendar events](images/image.png)

## Development notes

See [DEVELOPMENT.md](DEVELOPMENT.md) for the problems I ran into, the decisions behind the implementation, and how the sync evolved.
