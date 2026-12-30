"""Turn a Gemini 429 response into an error that is safe to show to users."""

import math
import re
from datetime import UTC, datetime

from courseflow.domain.exceptions import QuotaExceededError
from courseflow.domain.quota_day import next_quota_reset

_DEFAULT_RETRY_SECONDS = 60
_RETRY_DELAY = re.compile(r"retryDelay\W+(\d+(?:\.\d+)?)s")


def gemini_quota_error(response_text: str) -> QuotaExceededError:
    """Build the error for a 429. Callers log the raw text, because users see the message.

    Gemini names the limit in ``quotaId``, such as GenerateRequestsPerDayPerProjectPerModel.
    A daily 429 also has a ``retryDelay`` of seconds, which is wrong, so it is ignored.
    """
    if "PerDay" in response_text:
        seconds = (next_quota_reset() - datetime.now(UTC)).total_seconds()
        return QuotaExceededError(
            "The daily Gemini quota is used up. It resets at midnight Pacific time.",
            retry_after=max(1, math.ceil(seconds)),
            daily=True,
        )

    delay = _RETRY_DELAY.search(response_text)
    retry_after = max(1, math.ceil(float(delay[1]))) if delay else _DEFAULT_RETRY_SECONDS
    return QuotaExceededError(
        f"Gemini is receiving too many requests. Try again in {retry_after}s.",
        retry_after=retry_after,
    )
