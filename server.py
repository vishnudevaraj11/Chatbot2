"""
server.py
FastAPI web wrapper around ChronoBot so it can run as an HTTP service
(e.g. on Render), instead of only as a local CLI chat loop.

Exposes:
  GET  /            -> chat UI (WhatsApp-style), caches events in the browser
  GET  /calendar    -> calendar page (monthly grid + upcoming timeline)
  POST /api/chat    -> {"message": str, "session_id": str} -> {"reply": str}
  GET  /api/events  -> {"events": [...], "server_now": iso, "tz": "IST"}
  GET  /healthz     -> health check for Render

All timestamps are IST (see chrono_time.py). The chat UI mirrors the
server's event feed into the browser's localStorage so the calendar page
renders instantly (and offline) from the client-side cache, then refreshes
from /api/events in the background.
"""

import logging
import os

from dotenv import load_dotenv

load_dotenv()

logging.getLogger("langchain_core.callbacks").setLevel(logging.ERROR)
logging.getLogger("langchain_core.tracers").setLevel(logging.ERROR)

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

import database as db
from agent import build_agent
from chrono_time import now_ist_naive

app = FastAPI(title="ChronoBot")

db.init_db()
_agent = build_agent()


def extract_text(output) -> str:
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        parts = []
        for block in output:
            if isinstance(block, dict):
                if block.get("type") == "text" and "text" in block:
                    parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts) if parts else str(output)
    return str(output)


def _split_dt(value: str):
    """Split a stored 'YYYY-MM-DD[ HH:MM]' string into (date, time)."""
    if not value:
        return "", ""
    value = value.strip()
    date_part = value[:10]
    time_part = ""
    if len(value) > 10:
        # remainder may start with a space or 'T'
        rest = value[10:].lstrip("T ").strip()
        time_part = rest[:5]  # HH:MM
    return date_part, time_part


def build_events() -> dict:
    """Merge tasks (with a due date) and reminders into one event feed."""
    data = db.get_all_events()
    events = []

    for t in data["tasks"]:
        if not t.get("due_date"):
            continue  # tasks with no due date don't appear on the calendar
        date_part, time_part = _split_dt(t["due_date"])
        events.append(
            {
                "id": f"task-{t['id']}",
                "ref_id": t["id"],
                "type": "task",
                "title": t["title"],
                "description": t.get("description") or "",
                "date": date_part,
                "time": time_part,
                "datetime": t["due_date"],
                "status": t["status"],
            }
        )

    for r in data["reminders"]:
        date_part, time_part = _split_dt(r["remind_at"])
        events.append(
            {
                "id": f"reminder-{r['id']}",
                "ref_id": r["id"],
                "type": "reminder",
                "title": r["message"],
                "description": "",
                "date": date_part,
                "time": time_part,
                "datetime": r["remind_at"],
                "status": "fired" if r.get("fired") else "pending",
                "task_id": r.get("task_id"),
            }
        )

    # Sort chronologically; blanks last.
    events.sort(key=lambda e: (e["date"] == "", e["date"], e["time"]))

    return {
        "events": events,
        "server_now": now_ist_naive().isoformat(timespec="seconds"),
        "today": now_ist_naive().strftime("%Y-%m-%d"),
        "tz": "IST",
    }


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"


class ChatResponse(BaseModel):
    reply: str


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/api/events")
def api_events():
    return build_events()


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.message.strip():
        return ChatResponse(reply="")
    result = _agent.invoke(
        {"input": req.message},
        config={"configurable": {"session_id": req.session_id}},
    )
    return ChatResponse(reply=extract_text(result["output"]))


@app.get("/", response_class=HTMLResponse)
def index():
    return INDEX_HTML


@app.get("/calendar", response_class=HTMLResponse)
def calendar():
    return CALENDAR_HTML


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>ChronoBot</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/marked/12.0.2/marked.min.js"></script>
<style>
  :root {
    --header: #075E54;
    --header-2: #128C7E;
    --accent: #25D366;
    --bg-chat: #E5DDD5;
    --bubble-out: #DCF8C6;
    --bubble-in: #FFFFFF;
    --text: #111b21;
    --muted: #667781;
    --tick: #34B7F1;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body {
    margin: 0;
    font-family: "Segoe UI", Helvetica, Arial, sans-serif;
    display: flex;
    flex-direction: column;
    background: var(--bg-chat);
    color: var(--text);
    overflow: hidden;
  }
  #scroller {
    flex: 1;
    overflow-y: auto;
    background-color: var(--bg-chat);
    background-image:
      radial-gradient(circle at 20px 20px, rgba(0,0,0,0.035) 2px, transparent 2px),
      radial-gradient(circle at 55px 65px, rgba(0,0,0,0.03) 2px, transparent 2px);
    background-size: 75px 75px;
  }
  header {
    flex: none;
    background: var(--header);
    color: #fff;
    padding: 10px 16px;
    display: flex;
    align-items: center;
    gap: 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.25);
    z-index: 5;
  }
  header .avatar {
    width: 38px; height: 38px; border-radius: 50%;
    background: linear-gradient(135deg, var(--header-2), var(--accent));
    display: flex; align-items: center; justify-content: center;
    font-weight: 700; font-size: 15px; flex: none;
  }
  header .info { display: flex; flex-direction: column; line-height: 1.25; flex: 1; }
  header .info .name { font-size: 15.5px; font-weight: 600; }
  header .info .status { font-size: 12px; color: rgba(255,255,255,0.85); }
  header .info .status.typing { color: #d9fdd3; }
  header .cal-link {
    color: #fff; text-decoration: none; font-size: 13px; font-weight: 600;
    background: rgba(255,255,255,0.15); padding: 8px 12px; border-radius: 18px;
    display: inline-flex; align-items: center; gap: 6px; white-space: nowrap;
    transition: background 0.15s ease;
  }
  header .cal-link:hover { background: rgba(255,255,255,0.28); }
  #chat {
    padding: 14px 6% 14px;
    display: flex; flex-direction: column; gap: 2px;
    max-width: 900px; margin: 0 auto;
  }
  .row { display: flex; margin: 3px 0; opacity: 0; transform: translateY(6px); animation: fadeIn 0.25s ease forwards; }
  @keyframes fadeIn { to { opacity: 1; transform: translateY(0); } }
  .row.out { justify-content: flex-end; }
  .row.in  { justify-content: flex-start; }
  .bubble {
    position: relative; max-width: 72%; padding: 6px 10px 8px 10px;
    border-radius: 8px; font-size: 14.3px; line-height: 1.4;
    box-shadow: 0 1px 0.5px rgba(0,0,0,0.13);
  }
  .row.out .bubble { background: var(--bubble-out); border-top-right-radius: 2px; }
  .row.in .bubble { background: var(--bubble-in); border-top-left-radius: 2px; }
  .row.out .bubble::after {
    content: ""; position: absolute; top: 0; right: -7px; width: 0; height: 0;
    border-top: 7px solid var(--bubble-out); border-right: 7px solid transparent;
  }
  .row.in .bubble::after {
    content: ""; position: absolute; top: 0; left: -7px; width: 0; height: 0;
    border-top: 7px solid var(--bubble-in); border-left: 7px solid transparent;
  }
  .bubble .content { white-space: pre-wrap; word-break: break-word; }
  .bubble .content p { margin: 0 0 6px; }
  .bubble .content p:last-child { margin-bottom: 0; }
  .bubble .content ul, .bubble .content ol { margin: 4px 0; padding-left: 20px; }
  .bubble .content code { background: rgba(0,0,0,0.06); padding: 1px 4px; border-radius: 4px; font-size: 12.5px; }
  .meta { display: flex; justify-content: flex-end; align-items: center; gap: 3px; margin-top: 2px; font-size: 10.5px; color: var(--muted); float: right; margin-left: 8px; }
  .meta .check { color: var(--muted); }
  .row.out .meta .check.read { color: var(--tick); }
  .typingBubble { display: flex; gap: 4px; align-items: center; padding: 10px 12px; }
  .typingBubble span { width: 6px; height: 6px; border-radius: 50%; background: #a9adb1; animation: bounce 1.2s infinite ease-in-out; }
  .typingBubble span:nth-child(2) { animation-delay: 0.15s; }
  .typingBubble span:nth-child(3) { animation-delay: 0.3s; }
  @keyframes bounce { 0%, 60%, 100% { transform: translateY(0); opacity: 0.5; } 30% { transform: translateY(-4px); opacity: 1; } }
  .composer { flex: none; background: #f0f0f0; padding: 8px 10px; display: flex; align-items: center; gap: 8px; }
  form { flex: 1; display: flex; align-items: center; gap: 8px; max-width: 900px; margin: 0 auto; width: 100%; }
  input { flex: 1; border: none; outline: none; background: #fff; padding: 11px 16px; border-radius: 22px; font-size: 14.5px; box-shadow: 0 1px 1px rgba(0,0,0,0.08); }
  input::placeholder { color: #8696a0; }
  button { background: var(--accent); border: none; width: 42px; height: 42px; border-radius: 50%; flex: none; display: flex; align-items: center; justify-content: center; cursor: pointer; box-shadow: 0 1px 2px rgba(0,0,0,0.2); transition: transform 0.1s ease, opacity 0.15s ease; }
  button:hover:not(:disabled) { transform: scale(1.05); }
  button:disabled { opacity: 0.5; cursor: default; }
  button svg { width: 19px; height: 19px; fill: #fff; margin-left: 2px; }
</style>
</head>
<body>
  <header>
    <div class="avatar">C</div>
    <div class="info">
      <div class="name">ChronoBot</div>
      <div class="status" id="status">online \u00b7 IST</div>
    </div>
    <a class="cal-link" href="/calendar" title="Open calendar">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="#fff"><path d="M7 2v2H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2V2h-2v2H9V2H7zm12 7v10H5V9h14z"/></svg>
      Calendar
    </a>
  </header>

  <div id="scroller"><div id="chat"></div></div>

  <div class="composer">
    <form id="form">
      <input id="input" autocomplete="off" placeholder="Type a message" />
      <button type="submit" id="sendBtn" aria-label="Send">
        <svg viewBox="0 0 24 24"><path d="M2 21l21-9L2 3v7l15 2-15 2v7z"/></svg>
      </button>
    </form>
  </div>

<script>
  const chatEl = document.getElementById('chat');
  const scrollerEl = document.getElementById('scroller');
  const formEl = document.getElementById('form');
  const inputEl = document.getElementById('input');
  const sendBtn = document.getElementById('sendBtn');
  const statusEl = document.getElementById('status');

  const EVENTS_CACHE_KEY = 'chronobot_events';

  if (window.marked && marked.setOptions) { marked.setOptions({ breaks: true }); }

  // Render markdown when marked.js is available; otherwise fall back to safe
  // plain text (keeps the chat working even if the CDN script fails/offline).
  function renderRich(text) {
    if (window.marked && marked.parse) return marked.parse(text);
    const esc = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    return esc.replace(/\\n/g, '<br>');
  }

  let sessionId = localStorage.getItem('chronobot_session_id');
  if (!sessionId) {
    sessionId = crypto.randomUUID();
    localStorage.setItem('chronobot_session_id', sessionId);
  }

  // Cache the chat transcript per session so it survives page navigation
  // (e.g. going to the Calendar and back to the chat).
  const CHAT_CACHE_KEY = 'chronobot_chat_' + sessionId;
  let messages = [];
  function persistChat() {
    try { localStorage.setItem(CHAT_CACHE_KEY, JSON.stringify(messages)); } catch (e) {}
  }

  // Mirror the server's event feed into the browser (localStorage) so the
  // calendar page can render instantly & offline from this client cache.
  async function refreshEventsCache() {
    try {
      const res = await fetch('/api/events');
      if (!res.ok) return;
      const data = await res.json();
      data.cached_at = new Date().toISOString();
      localStorage.setItem(EVENTS_CACHE_KEY, JSON.stringify(data));
    } catch (err) { /* offline: keep whatever is already cached */ }
  }

  function scrollToBottom() { scrollerEl.scrollTop = scrollerEl.scrollHeight; }

  function timeNow() {
    const d = new Date();
    let h = d.getHours();
    const m = d.getMinutes().toString().padStart(2, '0');
    const ampm = h >= 12 ? 'PM' : 'AM';
    h = h % 12 || 12;
    return h + ':' + m + ' ' + ampm;
  }

  function addMessage(text, who, time, persist) {
    if (persist === undefined) persist = true;
    const stamp = time || timeNow();
    const row = document.createElement('div');
    row.className = 'row ' + who;
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    const content = document.createElement('div');
    content.className = 'content';
    if (who === 'in') { content.innerHTML = renderRich(text); }
    else { content.textContent = text; }
    bubble.appendChild(content);
    const meta = document.createElement('span');
    meta.className = 'meta';
    meta.innerHTML = stamp + (who === 'out' ? ' <span class="check read">&#10003;&#10003;</span>' : '');
    bubble.appendChild(meta);
    row.appendChild(bubble);
    chatEl.appendChild(row);
    scrollToBottom();
    if (persist) { messages.push({ text: text, who: who, time: stamp }); persistChat(); }
    return row;
  }

  function addTyping() {
    const row = document.createElement('div');
    row.className = 'row in';
    row.innerHTML = `<div class="bubble"><div class="typingBubble"><span></span><span></span><span></span></div></div>`;
    chatEl.appendChild(row);
    scrollToBottom();
    return row;
  }

  const GREETING = "Hi, I'm ChronoBot \\u{1F553}. Ask me to add a task, set a reminder, or check your schedule. Everything is scheduled in IST \u2014 open the Calendar to see your events.";

  // Restore the chat transcript from the browser cache, or show the greeting.
  function loadChat() {
    try {
      const raw = localStorage.getItem(CHAT_CACHE_KEY);
      if (raw) return JSON.parse(raw);
    } catch (e) {}
    return [];
  }
  const savedChat = loadChat();
  if (savedChat.length) {
    savedChat.forEach(function (m) { addMessage(m.text, m.who, m.time, false); });
    messages = savedChat;
  } else {
    addMessage(GREETING, 'in');
  }

  // Warm the events cache on load.
  refreshEventsCache();

  formEl.addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = inputEl.value.trim();
    if (!text) return;
    addMessage(text, 'out');
    inputEl.value = '';
    inputEl.disabled = true;
    sendBtn.disabled = true;
    statusEl.textContent = 'typing...';
    statusEl.classList.add('typing');
    const typingRow = addTyping();
    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, session_id: sessionId })
      });
      const data = await res.json();
      typingRow.remove();
      addMessage(data.reply || '(no response)', 'in');
      // The AI may have created/updated events -> refresh the browser cache.
      refreshEventsCache();
    } catch (err) {
      typingRow.remove();
      addMessage('Error reaching ChronoBot. Please try again.', 'in');
    } finally {
      statusEl.textContent = 'online \u00b7 IST';
      statusEl.classList.remove('typing');
      inputEl.disabled = false;
      sendBtn.disabled = false;
      inputEl.focus();
    }
  });

  inputEl.focus();
</script>
</body>
</html>
"""


CALENDAR_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>ChronoBot \u2014 Calendar</title>
<style>
  :root {
    --header: #075E54;
    --header-2: #128C7E;
    --accent: #25D366;
    --bg: #f0f2f5;
    --card: #ffffff;
    --text: #111b21;
    --muted: #667781;
    --task: #128C7E;
    --reminder: #f59e0b;
    --today: #25D366;
    --border: #e4e7ea;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body {
    margin: 0;
    font-family: "Segoe UI", Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    display: flex;
    flex-direction: column;
    min-height: 100%;
  }
  header {
    background: var(--header);
    color: #fff;
    padding: 12px 18px;
    display: flex;
    align-items: center;
    gap: 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.25);
  }
  header .title { font-size: 17px; font-weight: 700; flex: 1; }
  header .sub { font-size: 12px; color: rgba(255,255,255,0.8); font-weight: 400; }
  header a.back {
    color: #fff; text-decoration: none; font-size: 13px; font-weight: 600;
    background: rgba(255,255,255,0.15); padding: 8px 12px; border-radius: 18px;
    display: inline-flex; align-items: center; gap: 6px;
    transition: background 0.15s ease;
  }
  header a.back:hover { background: rgba(255,255,255,0.28); }
  .wrap {
    flex: 1; width: 100%; max-width: 1100px; margin: 0 auto; padding: 18px;
    display: grid; grid-template-columns: 1.6fr 1fr; gap: 18px;
  }
  @media (max-width: 880px) { .wrap { grid-template-columns: 1fr; } }
  .card { background: var(--card); border-radius: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); padding: 16px; }
  .cal-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
  .cal-head h2 { margin: 0; font-size: 18px; }
  .nav { display: flex; gap: 6px; align-items: center; }
  .nav button {
    border: 1px solid var(--border); background: #fff; cursor: pointer;
    width: 34px; height: 34px; border-radius: 8px; font-size: 16px; color: var(--text);
    display: flex; align-items: center; justify-content: center;
    transition: background 0.12s ease;
  }
  .nav button:hover { background: #f0f2f5; }
  .nav .today-btn { width: auto; padding: 0 12px; font-size: 13px; font-weight: 600; }
  .grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; }
  .dow { text-align: center; font-size: 11px; font-weight: 700; color: var(--muted); padding: 4px 0; text-transform: uppercase; }
  .day {
    min-height: 78px; border: 1px solid var(--border); border-radius: 8px;
    padding: 4px 5px; background: #fff; display: flex; flex-direction: column; gap: 2px;
    overflow: hidden;
  }
  .day.other { background: #fafbfc; color: #b8c0c6; }
  .day .num { font-size: 12px; font-weight: 600; align-self: flex-end; }
  .day.today { border-color: var(--today); box-shadow: inset 0 0 0 1px var(--today); }
  .day.today .num {
    background: var(--today); color: #fff; border-radius: 50%;
    width: 20px; height: 20px; display: flex; align-items: center; justify-content: center;
  }
  .pill {
    font-size: 10.5px; line-height: 1.25; border-radius: 4px; padding: 2px 5px;
    color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: default;
  }
  .pill.task { background: var(--task); }
  .pill.reminder { background: var(--reminder); }
  .pill.done { opacity: 0.5; text-decoration: line-through; }
  .more { font-size: 10px; color: var(--muted); padding-left: 3px; }
  .legend { display: flex; gap: 14px; margin-top: 12px; font-size: 12px; color: var(--muted); }
  .legend span { display: inline-flex; align-items: center; gap: 5px; }
  .dot { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
  .dot.task { background: var(--task); }
  .dot.reminder { background: var(--reminder); }

  .timeline h2 { margin: 0 0 12px; font-size: 18px; }
  .tl-group { margin-bottom: 14px; }
  .tl-date { font-size: 12px; font-weight: 700; color: var(--muted); text-transform: uppercase; margin-bottom: 6px; }
  .tl-item {
    display: flex; gap: 10px; padding: 9px 10px; border-radius: 9px;
    background: #f7f9fa; margin-bottom: 6px; border-left: 4px solid var(--task);
  }
  .tl-item.reminder { border-left-color: var(--reminder); }
  .tl-item.done { opacity: 0.55; }
  .tl-time { font-size: 12px; font-weight: 700; color: var(--text); min-width: 52px; }
  .tl-body { flex: 1; }
  .tl-title { font-size: 13.5px; font-weight: 600; }
  .tl-title.done { text-decoration: line-through; }
  .tl-meta { font-size: 11px; color: var(--muted); margin-top: 1px; text-transform: capitalize; }
  .empty { color: var(--muted); font-size: 13px; padding: 10px 2px; }
  .cache-note { font-size: 11px; color: var(--muted); margin-top: 8px; }
</style>
</head>
<body>
  <header>
    <div class="title">ChronoBot Calendar <span class="sub" id="tzsub">\u00b7 IST</span></div>
    <a class="back" href="/">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="#fff"><path d="M20 2H4a2 2 0 0 0-2 2v18l4-4h14a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2z"/></svg>
      Back to chat
    </a>
  </header>

  <div class="wrap">
    <section class="card">
      <div class="cal-head">
        <h2 id="monthLabel">\u2014</h2>
        <div class="nav">
          <button id="prevBtn" aria-label="Previous month">&#8249;</button>
          <button class="today-btn" id="todayBtn">Today</button>
          <button id="nextBtn" aria-label="Next month">&#8250;</button>
        </div>
      </div>
      <div class="grid" id="dowRow"></div>
      <div class="grid" id="calGrid"></div>
      <div class="legend">
        <span><span class="dot task"></span> Task due</span>
        <span><span class="dot reminder"></span> Reminder</span>
      </div>
      <div class="cache-note" id="cacheNote"></div>
    </section>

    <section class="card timeline">
      <h2>Upcoming</h2>
      <div id="timeline"></div>
    </section>
  </div>

<script>
  const EVENTS_CACHE_KEY = 'chronobot_events';
  const DOW = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
  const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];

  let state = { events: [], today: null, viewYear: null, viewMonth: null, cachedAt: null, serverNow: null };

  const dowRow = document.getElementById('dowRow');
  DOW.forEach(d => {
    const el = document.createElement('div');
    el.className = 'dow';
    el.textContent = d;
    dowRow.appendChild(el);
  });

  function parseYMD(str) {
    // 'YYYY-MM-DD' -> {y,m,d}. Returns null if invalid.
    if (!str || str.length < 10) return null;
    const y = +str.slice(0,4), m = +str.slice(5,7), d = +str.slice(8,10);
    if (!y || !m || !d) return null;
    return { y, m: m - 1, d };
  }

  function fmtTime(t) {
    if (!t) return 'All day';
    const [hStr, mStr] = t.split(':');
    let h = +hStr; const m = mStr || '00';
    const ampm = h >= 12 ? 'PM' : 'AM';
    h = h % 12 || 12;
    return h + ':' + m + ' ' + ampm;
  }

  function loadFromCache() {
    try {
      const raw = localStorage.getItem(EVENTS_CACHE_KEY);
      if (!raw) return false;
      const data = JSON.parse(raw);
      applyData(data);
      return true;
    } catch (e) { return false; }
  }

  function applyData(data) {
    state.events = Array.isArray(data.events) ? data.events : [];
    state.today = data.today || (data.server_now ? data.server_now.slice(0,10) : null);
    state.serverNow = data.server_now || null;
    state.cachedAt = data.cached_at || null;
    if (state.viewYear === null) {
      const t = parseYMD(state.today) || (function(){ const n = new Date(); return { y: n.getFullYear(), m: n.getMonth(), d: n.getDate() }; })();
      state.viewYear = t.y;
      state.viewMonth = t.m;
    }
    render();
  }

  async function refreshFromServer() {
    try {
      const res = await fetch('/api/events');
      if (!res.ok) return;
      const data = await res.json();
      data.cached_at = new Date().toISOString();
      localStorage.setItem(EVENTS_CACHE_KEY, JSON.stringify(data));
      applyData(data);
    } catch (e) { /* offline: keep cached view */ }
  }

  function eventsByDate() {
    const map = {};
    state.events.forEach(ev => {
      if (!ev.date) return;
      (map[ev.date] = map[ev.date] || []).push(ev);
    });
    Object.values(map).forEach(list => list.sort((a,b) => (a.time||'').localeCompare(b.time||'')));
    return map;
  }

  function renderCalendar() {
    const grid = document.getElementById('calGrid');
    grid.innerHTML = '';
    const y = state.viewYear, m = state.viewMonth;
    document.getElementById('monthLabel').textContent = MONTHS[m] + ' ' + y;

    const first = new Date(y, m, 1);
    const startDow = first.getDay();
    const daysInMonth = new Date(y, m + 1, 0).getDate();
    const daysInPrev = new Date(y, m, 0).getDate();
    const byDate = eventsByDate();

    const cells = [];
    for (let i = startDow - 1; i >= 0; i--) cells.push({ day: daysInPrev - i, other: true, mm: m - 1, yy: y });
    for (let d = 1; d <= daysInMonth; d++) cells.push({ day: d, other: false, mm: m, yy: y });
    while (cells.length % 7 !== 0) cells.push({ day: cells.length - (startDow + daysInMonth) + 1, other: true, mm: m + 1, yy: y });

    cells.forEach(cell => {
      const dayEl = document.createElement('div');
      dayEl.className = 'day' + (cell.other ? ' other' : '');
      let realY = cell.yy, realM = cell.mm;
      if (realM < 0) { realM = 11; realY -= 1; }
      if (realM > 11) { realM = 0; realY += 1; }
      const key = realY + '-' + String(realM + 1).padStart(2,'0') + '-' + String(cell.day).padStart(2,'0');
      if (key === state.today) dayEl.classList.add('today');

      const num = document.createElement('div');
      num.className = 'num';
      num.textContent = cell.day;
      dayEl.appendChild(num);

      const dayEvents = byDate[key] || [];
      dayEvents.slice(0, 3).forEach(ev => {
        const pill = document.createElement('div');
        pill.className = 'pill ' + ev.type + (ev.status === 'done' ? ' done' : '');
        pill.title = (ev.time ? fmtTime(ev.time) + ' \u2014 ' : '') + ev.title;
        pill.textContent = (ev.time ? ev.time + ' ' : '') + ev.title;
        dayEl.appendChild(pill);
      });
      if (dayEvents.length > 3) {
        const more = document.createElement('div');
        more.className = 'more';
        more.textContent = '+' + (dayEvents.length - 3) + ' more';
        dayEl.appendChild(more);
      }
      grid.appendChild(dayEl);
    });
  }

  function renderTimeline() {
    const tl = document.getElementById('timeline');
    tl.innerHTML = '';
    const todayStr = state.today || '';
    const upcoming = state.events
      .filter(ev => ev.date && ev.date >= todayStr)
      .sort((a,b) => (a.date + (a.time||'')).localeCompare(b.date + (b.time||'')));

    if (!upcoming.length) {
      const empty = document.createElement('div');
      empty.className = 'empty';
      empty.textContent = 'No upcoming events. Add one from the chat!';
      tl.appendChild(empty);
      return;
    }

    const groups = {};
    upcoming.forEach(ev => { (groups[ev.date] = groups[ev.date] || []).push(ev); });

    Object.keys(groups).sort().forEach(date => {
      const group = document.createElement('div');
      group.className = 'tl-group';
      const p = parseYMD(date);
      const label = document.createElement('div');
      label.className = 'tl-date';
      let text = date;
      if (p) {
        const dObj = new Date(p.y, p.m, p.d);
        text = DOW[dObj.getDay()] + ', ' + MONTHS[p.m].slice(0,3) + ' ' + p.d;
        if (date === todayStr) text += ' \u00b7 Today';
      }
      label.textContent = text;
      group.appendChild(label);

      groups[date].forEach(ev => {
        const item = document.createElement('div');
        item.className = 'tl-item ' + ev.type + (ev.status === 'done' ? ' done' : '');
        const time = document.createElement('div');
        time.className = 'tl-time';
        time.textContent = fmtTime(ev.time);
        const body = document.createElement('div');
        body.className = 'tl-body';
        const title = document.createElement('div');
        title.className = 'tl-title' + (ev.status === 'done' ? ' done' : '');
        title.textContent = ev.title;
        const meta = document.createElement('div');
        meta.className = 'tl-meta';
        meta.textContent = ev.type + (ev.status ? ' \u00b7 ' + ev.status : '');
        body.appendChild(title);
        body.appendChild(meta);
        item.appendChild(time);
        item.appendChild(body);
        group.appendChild(item);
      });
      tl.appendChild(group);
    });
  }

  function renderCacheNote() {
    const note = document.getElementById('cacheNote');
    if (state.cachedAt) {
      const d = new Date(state.cachedAt);
      note.textContent = 'Showing events cached in your browser \u00b7 last synced ' + d.toLocaleString();
    } else {
      note.textContent = 'Loading events\u2026';
    }
  }

  function render() {
    renderCalendar();
    renderTimeline();
    renderCacheNote();
  }

  document.getElementById('prevBtn').onclick = () => {
    state.viewMonth--; if (state.viewMonth < 0) { state.viewMonth = 11; state.viewYear--; } render();
  };
  document.getElementById('nextBtn').onclick = () => {
    state.viewMonth++; if (state.viewMonth > 11) { state.viewMonth = 0; state.viewYear++; } render();
  };
  document.getElementById('todayBtn').onclick = () => {
    const t = parseYMD(state.today) || (function(){ const n = new Date(); return { y: n.getFullYear(), m: n.getMonth() }; })();
    state.viewYear = t.y; state.viewMonth = t.m; render();
  };

  // 1) Instant render from the browser cache, 2) refresh from server.
  loadFromCache();
  if (state.viewYear === null) {
    const n = new Date();
    state.viewYear = n.getFullYear();
    state.viewMonth = n.getMonth();
    render();
  }
  refreshFromServer();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
