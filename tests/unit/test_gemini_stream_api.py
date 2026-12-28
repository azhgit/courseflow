"""Unit tests for Gemini streaming API wiring."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from courseflow.domain.exceptions import QuotaExceededError
from courseflow.infrastructure.llm.gemini import GeminiLLMClient


def _client(stream, **kwargs) -> tuple[GeminiLLMClient, list[dict[str, str]]]:
    client = GeminiLLMClient(api_key="test-key", **kwargs)
    calls: list[dict[str, str]] = []

    async def generate_content_stream(*, model: str, contents: str):
        calls.append({"model": model, "contents": contents})
        return stream()

    client.client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate_content_stream))
    )
    return client, calls


async def test_stream_yields_chunks_from_async_api() -> None:
    async def stream():
        yield SimpleNamespace(text="Hello ")
        yield SimpleNamespace(text="world")

    client, calls = _client(stream)

    assert [c async for c in client.stream(query="hi", context=["ctx"])] == ["Hello ", "world"]
    assert [c["model"] for c in calls] == [client.model_name]


async def test_other_requests_run_while_waiting_for_gemini() -> None:
    async def stream():
        for _ in range(3):
            await asyncio.sleep(0.1)
            yield SimpleNamespace(text="x")

    client, _ = _client(stream)
    ticks = 0

    async def other_request() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(other_request())
    async for _ in client.stream(query="hi", context=["ctx"]):
        pass
    task.cancel()

    assert ticks >= 10


async def test_stalled_stream_times_out() -> None:
    """The deadline must fire even when Gemini never sends another chunk."""

    async def stream():
        yield SimpleNamespace(text="first")
        await asyncio.sleep(60)
        yield SimpleNamespace(text="never")

    client, _ = _client(stream, timeout_seconds=0.2)
    received: list[str] = []
    started = time.monotonic()

    with pytest.raises(TimeoutError):
        async for chunk in client.stream(query="hi", context=["ctx"]):
            received.append(chunk)

    assert received == ["first"]
    assert time.monotonic() - started < 2


async def test_quota_error_midstream_is_mapped() -> None:
    async def stream():
        yield SimpleNamespace(text="first")
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    client, _ = _client(stream)

    with pytest.raises(QuotaExceededError):
        async for _ in client.stream(query="hi", context=["ctx"]):
            pass
