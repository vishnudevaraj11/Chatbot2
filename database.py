"""
database.py
Handles all persistent state for ChronoBot: tasks and reminders.
Uses plain sqlite3 (stdlib) so task/reminder state survives restarts,
independent of the conversation-memory store.

All timestamps are anchored to IST (see chrono_time.py) so scheduling is
correct regardless of the server's own timezone.
"""

import os
import sqlite3
from contextlib import contextmanager

from chrono_time import now_ist_naive

DB_PATH = os.getenv("CHRONOBOT_DB_PATH", "chronobot.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT DEFAULT '',
    due_date    TEXT,              -- ISO format YYYY-MM-DD or YYYY-MM-DD HH:MM (IST)
    status      TEXT DEFAULT 'pending',   -- pending | done | cancelled
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     INTEGER,
    message     TEXT NOT NULL,
    remind_at   TEXT NOT NULL,     -- ISO format YYYY-MM-DD HH:MM (IST)
    fired       INTEGER DEFAULT 0, -- 0 = pending, 1 = fired/acknowledged
    created_at  TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks (id)
);
"""


def _now() -> str:
    """Current IST timestamp as an ISO string (seconds precision)."""
    return now_ist_naive().isoformat(timespec="seconds")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)


# ---------- Task operations ----------

def create_task(title: str, due_date: str = "", description: str = "") -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (title, description, due_date, status, created_at) "
            "VALUES (?, ?, ?, 'pending', ?)",
            (title, description, due_date, _now()),
        )
        return cur.lastrowid


def list_tasks(status: str = "") -> list[sqlite3.Row]:
    with get_conn() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY due_date IS NULL, due_date ASC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY due_date IS NULL, due_date ASC"
            ).fetchall()
        return rows


def get_tasks_on_date(date_str: str) -> list[sqlite3.Row]:
    """date_str expected as YYYY-MM-DD; matches tasks due that day."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE due_date LIKE ? ORDER BY due_date ASC",
            (f"{date_str}%",),
        ).fetchall()
        return rows


def update_task_status(task_id: int, status: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE tasks SET status = ? WHERE id = ?", (status, task_id)
        )
        return cur.rowcount > 0


def get_task(task_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()


# ---------- Reminder operations ----------

def create_reminder(message: str, remind_at: str, task_id: int | None = None) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO reminders (task_id, message, remind_at, fired, created_at) "
            "VALUES (?, ?, ?, 0, ?)",
            (task_id, message, remind_at, _now()),
        )
        return cur.lastrowid


def get_reminders_on_date(date_str: str) -> list[sqlite3.Row]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE remind_at LIKE ? ORDER BY remind_at ASC",
            (f"{date_str}%",),
        ).fetchall()
        return rows


def list_upcoming_reminders() -> list[sqlite3.Row]:
    now = _now()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE remind_at >= ? AND fired = 0 ORDER BY remind_at ASC",
            (now,),
        ).fetchall()
        return rows


# ---------- Calendar / events feed ----------

def get_all_events() -> dict:
    """Return every task and reminder for calendar & timeline rendering.

    Returns a dict with two lists of plain dicts: 'tasks' and 'reminders'.
    The web layer merges these into a single event feed (see server.py).
    """
    with get_conn() as conn:
        tasks = conn.execute(
            "SELECT * FROM tasks ORDER BY due_date IS NULL, due_date ASC"
        ).fetchall()
        reminders = conn.execute(
            "SELECT * FROM reminders ORDER BY remind_at ASC"
        ).fetchall()
        return {
            "tasks": [dict(r) for r in tasks],
            "reminders": [dict(r) for r in reminders],
        }
