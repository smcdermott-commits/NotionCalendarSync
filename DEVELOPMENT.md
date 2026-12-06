# Development Notes

This file records the main problems, decisions, and improvements behind the project. I kept the notes focused on the reasoning behind each change rather than listing every small edit.

## Current behavior

The sync reads assignment records from the Notion Deadlines database and uses the linked course page to determine the event title and, when needed, the event time.

- An assignment with no deadline or no linked course is skipped.
- An assignment with no saved Google event ID gets a new event. The new ID is written back to Notion.
- An assignment with an existing event ID updates that event rather than creating a duplicate.
- An assignment marked Done has its linked event deleted. The ID is cleared in Notion only after deletion succeeds.
- Explicit Notion deadline times take priority over the course meeting schedule.
- Date-only deadlines use the course's start time for that weekday, or 10:00 AM if the course does not meet that day.
- Events default to 30 minutes unless Notion provides an explicit start and end time.

## Design decisions and iterations

### Making repeated runs safe

**Problem:** GitHub Actions runs the script repeatedly. Creating a new event every time would quickly fill the calendar with duplicates.

**Decision:** Store the Google Calendar event ID in a rich-text property on each Notion assignment. That ID acts as the link between the two services.

**Result:** Later runs can update the existing event. When an assignment is completed, the same ID identifies the event to delete.

### Handling course schedules that vary by weekday

**Problem:** Some courses meet at different times on different days. A single course-level time would place deadlines incorrectly when the due date falls on another meeting day.

**Decision:** Parse the weekday code at the beginning of each schedule line and compare it with the weekday of the assignment deadline.

For example:

```text
MW 11:15 AM - 12:00 PM
TH 9:35 AM - 10:50 AM
```

The parser treats TH and SU as two-character day codes so they are not mistaken for separate weekday entries.

**Result:** A Thursday deadline can use the Thursday meeting time rather than the Monday/Wednesday time.

### Supporting explicit deadline times

**Problem:** Not every assignment is due at the normal class meeting time. Some deadlines include a specific time or time range directly in Notion.

**Decision:** Give an explicit Notion time priority over the course schedule. If Notion provides an end time, use it; otherwise, create a 30-minute event.

**Result:** The course schedule is only used when the deadline is date-only.

### Choosing a fallback time

**Problem:** An assignment can be due on a day when its course does not meet. In that case, there is no matching course time to use.

**Decision:** Use 10:00 AM as a predictable fallback rather than skipping the assignment.

**Result:** Date-only deadlines still appear in Calendar even when the course has no meeting on that weekday.

### Moving scheduled execution to GitHub Actions

**Problem:** Running the script manually meant the calendar could become stale whenever I forgot to start it.

**Decision:** Add a scheduled GitHub Actions workflow, with a manual trigger for testing and troubleshooting.

**Result:** The sync can run on a recurring schedule without depending on my personal computer being on.

### Keeping credentials out of source control

**Problem:** The integration needs a Notion token and Google OAuth credentials. Committing either would expose access to personal data.

**Decision:** Keep local credentials in ignored files and store the values needed by the scheduled workflow as GitHub Actions secrets.

**Result:** The repository can be public without publishing API credentials. The workflow writes the OAuth token to its temporary runner at execution time.

### Separating scheduling logic from API execution

**Problem:** When API clients were initialized as soon as the Python file was imported, it was difficult to test the scheduling code without credentials.

**Decision:** Keep parsing and event-building functions independent of live API calls, and initialize the Notion and Google clients only when the script is run.

**Result:** The most important scheduling behavior can be tested offline, without connecting to either service.

### Recovering from deleted Calendar events

**Problem:** A Notion assignment can retain an event ID after its matching event has been deleted directly in Google Calendar. Updating that stale ID returns a 404 and can stop the sync.

**Decision:** Treat a 404 during an event update as a missing event, create a replacement, and write the replacement ID back to Notion. Other API errors still surface instead of being mistaken for a missing event.

**Result:** A stale Notion reference is repaired automatically, and the rest of the sync can continue.

### Handling larger Notion databases

**Problem:** Notion returns database query results in pages. Reading only the first response could leave later assignments unsynchronized.

**Decision:** Follow the pagination cursor until the query has no more results.

**Result:** A sync processes the full result set returned by the database query rather than silently stopping after its first page.

## Testing

Run the offline tests from the repository root:

```bash
python -m unittest discover -s tests -v
```

The tests cover weekday parsing, day-specific schedule matching, noon-crossing time ranges, explicit deadline times, and default event timing. They do not make live Notion or Google Calendar requests.
