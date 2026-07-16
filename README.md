# ChronoBot — Conversational Task Automation Agent

A LangChain agent with tool-calling capabilities that manages tasks, reminders,
and schedule lookups through natural conversation. Conversation memory and
task state both persist to SQLite, so context and data survive across sessions.

**Stack:** Python · LangChain · OpenAI/Gemini API · Tool Calling · SQLite · FastAPI

## What's new

- **IST timing** — all task/reminder scheduling and calendar logic is anchored
  to **India Standard Time (Asia/Kolkata, UTC+05:30)** via `chrono_time.py`, so
  times are correct even when hosted on a UTC server (Render). The agent's
  `get_current_datetime` tool returns IST.
- **Browser caching** — the web chat mirrors the server's event feed into the
  browser's `localStorage` (key `chronobot_events`) after every message and on
  load. The calendar renders instantly from this client-side cache, then
  refreshes from `/api/events` in the background (works offline from cache).
- **Calendar page** (`/calendar`) — shows every AI-scheduled event two ways:
  a **monthly calendar grid** (with month navigation + today highlight) and an
  **Upcoming timeline** grouped by day. Tasks-with-due-dates and reminders are
  color-coded.

## Architecture

```
chronobot/
├── chrono_time.py   # IST (Asia/Kolkata) timezone helpers used everywhere
├── database.py      # SQLite schema + CRUD for tasks & reminders + events feed
├── chrono_tools.py  # LangChain @tool functions the agent can call (IST-aware)
├── agent.py         # ChatOpenAI/Gemini + create_tool_calling_agent + persistent memory
├── main.py          # CLI chat loop
├── server.py        # FastAPI: chat UI, /calendar page, /api/events feed
├── requirements.txt
└── .env.example
```

- **Agentic design** (`agent.py`, `chrono_tools.py`): a `create_tool_calling_agent` wraps
  `ChatOpenAI` with five tools — `create_task`, `list_tasks`, `update_task_status`,
  `calendar_lookup`, and `schedule_reminder`. The model reasons over user intent
  and chains tool calls to complete multi-step requests, e.g. "Add a task to
  submit the report by Friday and remind me the day before."
- **Memory & state**:
  - Conversation memory is persisted with `SQLChatMessageHistory`
    (`chronobot_memory.db`), wired in via `RunnableWithMessageHistory`, keyed
    by `session_id` — so the same session resumes with full context after
    restarting the program.
  - Task/reminder state is persisted separately to `chronobot.db` via plain
    `sqlite3` in `database.py`, independent of conversation memory.

## Setup

1. **Clone/copy the project files** into a directory.

2. **Create a virtual environment and install dependencies:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate   # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Configure your API key:**
   ```bash
   cp .env.example .env
   # then edit .env and set OPENAI_API_KEY=sk-...
   ```

4. **Run ChronoBot:**
   ```bash
   python main.py
   ```
   Optionally use a named session so different threads keep separate memory:
   ```bash
   python main.py --session work
   ```

## Example conversation

```
You: Add a task to review the Q3 budget, due 2026-07-10
ChronoBot: Created task #1: 'Review the Q3 budget' (due 2026-07-10).

You: Remind me about it the day before at 9am
ChronoBot: Reminder #1 set for 2026-07-09 09:00: 'Review the Q3 budget' (linked to task #1).

You: What's on my calendar for July 9th?
ChronoBot: Schedule for 2026-07-09:
  Reminder #1 at 2026-07-09 09:00: Review the Q3 budget

You: Mark task 1 as done
ChronoBot: Task #1 marked as done.
```

Exit the chat with `exit` or `quit`. Restart the program later (same `--session`
value) and ChronoBot will still remember the conversation and all tasks/reminders.

## Using Gemini (Google AI Studio) instead of OpenAI

ChronoBot can run on Gemini instead of OpenAI — `agent.py` picks the backend
based on `CHRONOBOT_PROVIDER`.

1. Install the Gemini integration: `pip install langchain-google-genai`
2. Get a key from [Google AI Studio](https://aistudio.google.com/apikey)
3. In `.env`, set:
   ```
   GOOGLE_API_KEY=your_google_ai_studio_key_here
   CHRONOBOT_PROVIDER=gemini
   CHRONOBOT_MODEL=gemini-2.5-flash
   ```
4. Run `python main.py` as usual.

Everything else (tools, SQLite task storage, persistent conversation memory)
works unchanged — only the LLM class swaps out, since Gemini models support
tool/function calling in the same way `create_tool_calling_agent` expects.

## Notes / extending this project

- Swap `gpt-4o-mini` for another OpenAI model (or `gemini-2.5-flash`/`gemini-3-pro-preview`
  for Gemini) via the `CHRONOBOT_MODEL` env var.
- `calendar_lookup` currently reads from the local tasks/reminders tables; you
  could extend it to call a real calendar API (Google Calendar, Outlook) and
  merge external events into the same summary.
- To add proactive reminder delivery (e.g. actually notifying the user at
  `remind_at`), pair `db.list_upcoming_reminders()` with a background scheduler
  such as APScheduler.
- Data files created at runtime: `chronobot.db` (tasks/reminders) and
  `chronobot_memory.db` (conversation history) — both git-ignorable.
