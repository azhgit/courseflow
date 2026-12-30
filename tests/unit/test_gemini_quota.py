"""Gemini 429 responses become clear messages without the raw response."""

import httpx
import pytest
from google.genai.errors import ClientError

from courseflow.domain.exceptions import QuotaExceededError
from courseflow.infrastructure.gemini_quota import gemini_quota_error
from courseflow.infrastructure.llm.gemini import GeminiLLMClient


def _body(quota_id: str, delay: str = "19.4s") -> dict:
    """A Gemini 429 body, shortened."""
    return {
        "error": {
            "code": 429,
            "message": "You exceeded your current quota. Please retry in 19.4s.",
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [{"quotaId": quota_id, "quotaValue": "20"}],
                },
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay},
            ],
        }
    }


DAILY = _body("GenerateRequestsPerDayPerProjectPerModel-FreeTier")
PER_MINUTE = _body("GenerateRequestsPerMinutePerProjectPerModel-FreeTier")


def _texts(body: dict) -> list[str]:
    """The two forms the clients see: the SDK error and the HTTP body."""
    return [str(ClientError(429, body)), httpx.Response(429, json=body).text]


@pytest.mark.parametrize("text", _texts(DAILY))
def test_daily_limit_waits_for_the_reset(text):
    error = gemini_quota_error(text)

    assert error.daily
    assert error.message == "The daily Gemini quota is used up. It resets at midnight Pacific time."
    assert 0 < error.retry_after <= 25 * 3600


@pytest.mark.parametrize("text", _texts(PER_MINUTE))
def test_per_minute_limit_uses_the_delay_from_gemini(text):
    error = gemini_quota_error(text)

    assert not error.daily
    assert error.retry_after == 20
    assert error.message == "Gemini is receiving too many requests. Try again in 20s."


def test_unknown_429_waits_one_minute():
    assert gemini_quota_error("429").retry_after == 60


async def test_answer_and_stream_hide_the_raw_response():
    class Models:
        def generate_content(self, **_):
            raise ClientError(429, DAILY)

        async def generate_content_stream(self, **_):
            raise ClientError(429, DAILY)

    client = GeminiLLMClient(api_key="test-key")
    models = Models()
    client.client = type("C", (), {"models": models, "aio": type("A", (), {"models": models})})

    with pytest.raises(QuotaExceededError) as answer:
        await client.generate_answer("q", ["doc"])
    with pytest.raises(QuotaExceededError) as stream:
        async for _ in client.stream("q", ["doc"]):
            pass

    for error in (answer.value, stream.value):
        assert error.daily
        assert "RESOURCE_EXHAUSTED" not in error.message
