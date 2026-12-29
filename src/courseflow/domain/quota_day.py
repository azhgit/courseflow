"""The quota day used by Gemini.

Gemini resets its daily limits at midnight Pacific time. The daily budget must use the same
day, or the app would offer new requests while Gemini still rejects them.
"""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

_GEMINI_TIMEZONE = ZoneInfo("America/Los_Angeles")


def quota_day(now: datetime | None = None) -> str:
    """Return the current quota day as YYYY-MM-DD."""
    return (now or datetime.now(UTC)).astimezone(_GEMINI_TIMEZONE).date().isoformat()


def next_quota_reset(now: datetime | None = None) -> datetime:
    """Return the next daily reset time, in UTC."""
    today = (now or datetime.now(UTC)).astimezone(_GEMINI_TIMEZONE).date()
    midnight = datetime.combine(today + timedelta(days=1), time.min, tzinfo=_GEMINI_TIMEZONE)
    return midnight.astimezone(UTC)
