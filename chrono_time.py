"""
chrono_time.py
Centralized timezone handling for ChronoBot.

All timestamps in ChronoBot are anchored to IST (India Standard Time,
Asia/Kolkata, UTC+05:30). This way tasks and reminders are created,
compared, and displayed in the user's local time even when the server
itself runs in a different timezone (e.g. Render hosts run in UTC).
"""

from datetime import datetime

try:
    # Python 3.9+ standard library. Requires OS tz database or the
    # `tzdata` pip package (declared in requirements.txt).
    from zoneinfo import ZoneInfo

    IST = ZoneInfo("Asia/Kolkata")
except Exception:  # pragma: no cover - fallback if zoneinfo/tzdata missing
    import pytz

    IST = pytz.timezone("Asia/Kolkata")

TZ_LABEL = "IST"


def now_ist() -> datetime:
    """Current wall-clock time in IST (timezone-aware)."""
    return datetime.now(IST)


def now_ist_naive() -> datetime:
    """Current IST time as a naive datetime.

    Used for storing/formatting ISO strings so stored timestamps and
    comparisons stay in a single consistent IST wall-clock representation
    (matching how tasks/reminders are written as 'YYYY-MM-DD HH:MM').
    """
    return now_ist().replace(tzinfo=None)


def today_ist_str() -> str:
    """Current IST calendar date as 'YYYY-MM-DD'."""
    return now_ist().strftime("%Y-%m-%d")
