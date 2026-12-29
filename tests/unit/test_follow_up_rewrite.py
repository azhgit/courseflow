"""Follow-up questions are rewritten for retrieval, and only for retrieval."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from courseflow.application.rag_service import RAGService
from courseflow.domain.exceptions import QuotaExceededError
from courseflow.domain.models import (
    Document,
    DocumentMetadata,
    Query,
    SearchResult,
    TokenUsage,
)
from courseflow.infrastructure.llm import gemini
from courseflow.infrastructure.llm.gemini import GeminiLLMClient

HISTORY = "User: What is photosynthesis?\n\nAssistant: Plants turn light into energy."
FOLLOW_UP = "Where does it happen?"
STANDALONE = "Where does photosynthesis happen?"


@pytest.fixture
def ports():
    metadata = DocumentMetadata(
        source="docs/biology/photosynthesis.md", subject="biology", chunk_index=0, total_chunks=1
    )
    document = Document(id="1", content="Chloroplasts. " * 20, metadata=metadata)
    store, llm = AsyncMock(), AsyncMock()
    store.search.return_value = [SearchResult(document=document, similarity_score=0.9)]
    llm.generate_answer.return_value = (
        "In chloroplasts.",
        TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    )
    return SimpleNamespace(embedding=AsyncMock(), store=store, llm=llm, repo=AsyncMock())


@pytest.fixture
def service(ports):
    return RAGService(ports.embedding, ports.store, ports.llm, ports.repo)


async def test_rewrite_is_returned(service, ports):
    ports.llm.rewrite_question.return_value = STANDALONE

    assert await service.rewrite_follow_up(FOLLOW_UP, HISTORY) == STANDALONE
    ports.llm.rewrite_question.assert_awaited_once_with(FOLLOW_UP, HISTORY)


@pytest.mark.parametrize("error", [TimeoutError(), QuotaExceededError("429"), ValueError("bad")])
async def test_failed_rewrite_falls_back_to_the_question(service, ports, error):
    ports.llm.rewrite_question.side_effect = error

    assert await service.rewrite_follow_up(FOLLOW_UP, HISTORY) == FOLLOW_UP


@pytest.mark.parametrize("reply", ["", "x" * 1001])
async def test_unusable_rewrite_falls_back_to_the_question(service, ports, reply):
    ports.llm.rewrite_question.return_value = reply

    assert await service.rewrite_follow_up(FOLLOW_UP, HISTORY) == FOLLOW_UP


async def test_search_uses_the_rewrite_and_the_answer_uses_the_original(service, ports):
    await service.answer_query(
        Query(text=FOLLOW_UP, search_text=STANDALONE), conversation_history=HISTORY
    )

    ports.embedding.generate_embedding.assert_awaited_once_with(STANDALONE)
    assert ports.llm.generate_answer.call_args.kwargs["query"] == FOLLOW_UP
    assert ports.repo.save_query.call_args.kwargs["query_text"] == FOLLOW_UP


async def test_stream_searches_with_the_rewrite(service, ports):
    asked = []

    async def stream(query, context):
        asked.append(query)
        yield "In chloroplasts."

    ports.llm.stream = stream
    query = Query(text=FOLLOW_UP, search_text=STANDALONE)

    assert [text async for text, _ in service.stream_query(query)] == ["In chloroplasts."]
    ports.embedding.generate_embedding.assert_awaited_once_with(STANDALONE)
    assert asked == [FOLLOW_UP]


def _gemini(generate_content) -> GeminiLLMClient:
    client = GeminiLLMClient(api_key="test-key")
    client.client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    )
    return client


async def test_gemini_receives_history_and_question():
    generate = AsyncMock(return_value=SimpleNamespace(text=f" {STANDALONE}\n"))

    assert await _gemini(generate).rewrite_question(FOLLOW_UP, HISTORY) == STANDALONE
    prompt = generate.call_args.kwargs["contents"]
    assert HISTORY in prompt
    assert FOLLOW_UP in prompt


async def test_slow_gemini_rewrite_times_out(monkeypatch):
    monkeypatch.setattr(gemini, "REWRITE_TIMEOUT_SECONDS", 0.05)

    async def stalled(**_):
        await asyncio.sleep(60)

    with pytest.raises(TimeoutError):
        await _gemini(stalled).rewrite_question(FOLLOW_UP, HISTORY)
