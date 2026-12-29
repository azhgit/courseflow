"""The quota day follows Gemini, which resets at midnight Pacific time."""

from datetime import UTC, datetime

import pytest

from courseflow.domain.quota_day import next_quota_reset, quota_day


@pytest.mark.parametrize(
    ("now", "day", "reset"),
    [
        # Winter: Pacific is UTC-8, so midnight UTC does not start a new quota day.
        ((2026, 12, 30, 7, 59), "2026-12-29", (2026, 12, 30, 8)),
        ((2026, 12, 30, 8, 0), "2026-12-30", (2026, 12, 31, 8)),
        # Summer: Pacific is UTC-7.
        ((2026, 7, 1, 6, 59), "2026-06-30", (2026, 7, 1, 7)),
        # The clocks change on this day, so the reset moves from 08:00 to 07:00 UTC.
        ((2026, 3, 8, 12, 0), "2026-03-08", (2026, 3, 9, 7)),
    ],
)
def test_quota_day_and_reset(now, day, reset):
    moment = datetime(*now, tzinfo=UTC)

    assert quota_day(moment) == day
    assert next_quota_reset(moment) == datetime(*reset, tzinfo=UTC)
