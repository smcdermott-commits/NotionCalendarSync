# Development Notes

A concise record of the engineering decisions behind the synchronization
system: the problem each iteration addressed, the implementation, and the
resulting behavior.

## Synchronization behavior

### Create, update, and deduplicate events

**Problem:** Repeated scheduled runs must not create a new Calendar event for
an assignment that already has one. Changes made in Notion should also appear
in Calendar.

**Implementation:** Each Notion assignment stores its corresponding Google
Calendar event ID in the Google Event ID property. The sync uses that ID to
update an existing event; when no ID exists, it creates an event and writes
the returned ID back to Notion.

**Result:** Later runs can find and update the same event instead of creating
duplicates.

### Remove events when assignments are completed

**Problem:** Completing an assignment in Notion should remove its reminder
from Google Calendar.

**Implementation:** When an assignment's status is Done, the sync deletes the
event referenced by its stored ID. It clears the Notion property only after
the deletion succeeds.

**Result:** Completed work is removed from the calendar without discarding
the reference when a deletion fails.

### Match class times to the deadline weekday

**Problem:** Some courses meet at different times depending on the day, so a
single fixed time per course can place deadlines incorrectly.

**Implementation:** The scheduler determines the weekday of a date-only
deadline, tokenizes the course's compact day codes, and selects the matching
schedule line.

**Result:** A Thursday deadline can use the Thursday meeting time rather than
the Monday/Wednesday time.

### Respect explicit deadline times

**Problem:** Some assignments have a specific deadline time that differs
from the normal class meeting time—or are due on a day the course does not
meet.

**Implementation:** A time included directly in the Notion date property takes
priority. Date-only deadlines use the matching course start time, with a
10:00 AM fallback when no meeting is scheduled that day.

**Result:** Explicit deadline information takes precedence over inferred
course timing.

### Make events visible in Calendar

**Problem:** Very short events were difficult to notice in a calendar view.

**Implementation:** Date-only deadlines receive a default 30-minute event
duration. Explicit Notion date ranges retain their supplied start and end.

**Result:** Deadline reminders are easier to see while preserving explicitly
entered durations.

## Automation and credential handling

### Run without a personal computer

**Problem:** Local execution required the developer's computer to be available.

**Implementation:** GitHub Actions installs dependencies and runs the sync on a
two-hour schedule. A manual workflow trigger supports testing.

**Result:** Synchronization runs in GitHub-hosted automation.

### Keep credentials out of source control

**Problem:** The Notion integration token and Google OAuth credentials are
required at runtime but must not be exposed in a public repository.

**Implementation:** Local credentials are stored in ignored files. GitHub
Actions receives values through repository secrets and writes temporary
runtime files during the job.

**Result:** The repository can remain public without committing API tokens
or OAuth credentials.

## Reliability improvements

Scheduling and property-parsing helpers are independent from API
initialization. This makes core behavior testable without live accounts,
network access, or real credentials.

Run the offline suite with:

```bash
python -m unittest discover -s tests -v
```
