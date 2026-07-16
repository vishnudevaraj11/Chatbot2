"""
chrono_tools.py
Defines the tool-calling surface ChronoBot's agent can invoke:
  - get_current_datetime
  - create_task
  - list_tasks
  - update_task_status
  - calendar_lookup
  - schedule_reminder

Each tool is a thin, well-typed wrapper around database.py so the LLM
gets clear docstrings/schemas to reason over when chaining multi-step
workflows (e.g. "create a task, then remind me the day before").

All date/time reasoning is grounded in IST (see chrono_time.py) so the
agent schedules tasks at the correct local time.
"""

from datetime import timedelta
from typing import Optional

from langchain_core.tools import tool

import database as db
from chrono_time import now_ist, now_ist_naive


@tool
def get_current_datetime() -> str:
    """Get the current real-world date and time in IST (India Standard Time).

    Always call this tool first whenever the user mentions a relative date or
    time reference (e.g. "today", "tomorrow", "next Friday", "in 3 days",
    "this evening") before creating a task or reminder, so due dates and
    reminder times are calculated correctly. Do not guess the current date.

    Returns:
        The current IST date and time as a string, e.g.
        "2026-07-15 13:30 (Wednesday) IST", along with the day of the week.
    """
    now = now_ist()
    return now.strftime("%Y-%m-%d %H:%M (%A) IST")


@tool
def create_task(title: str, due_date: str = "", description: str = "") -> str:
    """Create a new task/todo item.

    Args:
        title: Short title of the task, e.g. "Submit expense report".
        due_date: Optional due date/time in ISO format (interpreted as IST),
            e.g. "2026-07-10" or "2026-07-10 15:00". Leave blank if there is
            no due date.
        description: Optional longer description or notes for the task.

    Returns:
        A confirmation string including the new task's ID.
    """
    task_id = db.create_task(title=title, due_date=due_date, description=description)
    due_msg = f" (due {due_date} IST)" if due_date else ""
    return f"Created task #{task_id}: '{title}'{due_msg}."


@tool
def list_tasks(status: str = "") -> str:
    """List tasks, optionally filtered by status.

    Args:
        status: One of "pending", "done", "cancelled". Leave blank to list all tasks.

    Returns:
        A human-readable list of matching tasks with their IDs, titles, due dates, and status.
    """
    rows = db.list_tasks(status=status)
    if not rows:
        return "No tasks found."
    lines = []
    for r in rows:
        due = f" | due {r['due_date']}" if r["due_date"] else ""
        lines.append(f"#{r['id']} [{r['status']}] {r['title']}{due}")
    return "\n".join(lines)


@tool
def update_task_status(task_id: int, status: str) -> str:
    """Update the status of an existing task.

    Args:
        task_id: The numeric ID of the task to update.
        status: New status, one of "pending", "done", "cancelled".

    Returns:
        A confirmation or error message.
    """
    if status not in {"pending", "done", "cancelled"}:
        return "Invalid status. Use 'pending', 'done', or 'cancelled'."
    ok = db.update_task_status(task_id, status)
    if not ok:
        return f"No task found with ID #{task_id}."
    return f"Task #{task_id} marked as {status}."


@tool
def calendar_lookup(date: str) -> str:
    """Look up everything scheduled (tasks due and reminders) on a given date.

    Args:
        date: Date in ISO format, e.g. "2026-07-10". Use "today" or "tomorrow"
            to mean the current/next IST date.

    Returns:
        A summary of tasks due and reminders set for that date.
    """
    key = date.strip().lower()
    if key == "today":
        date = now_ist_naive().strftime("%Y-%m-%d")
    elif key == "tomorrow":
        date = (now_ist_naive() + timedelta(days=1)).strftime("%Y-%m-%d")

    tasks = db.get_tasks_on_date(date)
    reminders = db.get_reminders_on_date(date)

    if not tasks and not reminders:
        return f"Nothing scheduled on {date}."

    lines = [f"Schedule for {date} (IST):"]
    for t in tasks:
        lines.append(f"  Task #{t['id']}: {t['title']} [{t['status']}]")
    for r in reminders:
        lines.append(f"  Reminder #{r['id']} at {r['remind_at']}: {r['message']}")
    return "\n".join(lines)


@tool
def schedule_reminder(message: str, remind_at: str, task_id: Optional[int] = None) -> str:
    """Schedule a reminder, optionally linked to an existing task.

    Args:
        message: The reminder text, e.g. "Follow up with client".
        remind_at: When to remind, ISO format (interpreted as IST),
            e.g. "2026-07-09 09:00".
        task_id: Optional ID of a task this reminder relates to.

    Returns:
        A confirmation string including the new reminder's ID.
    """
    if task_id is not None and db.get_task(task_id) is None:
        return f"No task found with ID #{task_id}; reminder not created."
    reminder_id = db.create_reminder(message=message, remind_at=remind_at, task_id=task_id)
    link = f" (linked to task #{task_id})" if task_id else ""
    return f"Reminder #{reminder_id} set for {remind_at} IST: '{message}'{link}."


ALL_TOOLS = [
    get_current_datetime,
    create_task,
    list_tasks,
    update_task_status,
    calendar_lookup,
    schedule_reminder,
]
