"""Tests for which embedding failures are retried."""

import httpx
import pytest

from courseflow.domain.exceptions import QuotaExceededError, ServiceUnavailableError
from courseflow.infrastructure.embeddings.gemini import GeminiEmbeddingClient, _retry_wait

OK = httpx.Response(200, json={"embedding": {"values": [0.1, 0.2]}})


@pytest.fixture
def embed(monkeypatch):
    """Return (call, requests). Responses are served in order and waits are skipped."""

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(GeminiEmbeddingClient.generate_embedding.retry, "sleep", no_sleep)
    requests = []

    def _build(*responses):
        queue = list(responses)

        def handler(request):
            requests.append(request)
            item = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(item, Exception):
                raise item
            return item

        client = GeminiEmbeddingClient(api_key="k")
        client.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return client.generate_embedding("text")

    return _build, requests


@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.ConnectError("reset")])
async def test_transient_failures_are_retried(embed, failure):
    build, requests = embed
    assert await build(failure, OK) == [0.1, 0.2]
    assert len(requests) == 2


async def test_invalid_key_fails_immediately(embed):
    build, requests = embed
    with pytest.raises(httpx.HTTPStatusError):
        await build(httpx.Response(400))
    assert len(requests) == 1


async def test_retries_stop_after_five_attempts(embed):
    build, requests = embed
    with pytest.raises(ServiceUnavailableError):
        await build(httpx.Response(500))
    assert len(requests) == 5


async def test_used_up_daily_quota_is_not_retried(embed):
    build, requests = embed
    with pytest.raises(QuotaExceededError) as error:
        await build(httpx.Response(429, json={"quotaId": "EmbedContentRequestsPerDay"}))
    assert error.value.daily
    assert "quotaId" not in error.value.message
    assert len(requests) == 1


async def test_per_minute_quota_is_retried(embed):
    build, requests = embed
    assert await build(httpx.Response(429), OK) == [0.1, 0.2]
    assert len(requests) == 2


def test_quota_errors_wait_longer():
    class State:
        attempt_number = 1

        def __init__(self, error):
            self.outcome = type("O", (), {"exception": lambda _self: error})()

    quota = _retry_wait(State(QuotaExceededError("q")))
    transient = _retry_wait(State(ServiceUnavailableError("s")))
    assert (transient, quota) == (1, 5)
