"""before_generate runs between the search and the LLM call, so it can count real usage."""

from unittest.mock import AsyncMock

import pytest

from courseflow.application.rag_service import RAGService
from courseflow.domain.exceptions import DailyQuotaExceededError, NoRelevantDocumentsError
from courseflow.domain.models import Document, DocumentMetadata, Query, SearchResult

QUERY = Query(text="What is photosynthesis?")


class Pipeline:
    """The real service with fake ports. ``steps`` records the order of the calls."""

    def __init__(self, similarity: float) -> None:
        self.steps: list[str] = []
        metadata = DocumentMetadata(
            source="docs/biology/photosynthesis.md",
            subject="biology",
            chunk_index=0,
            total_chunks=1,
        )
        document = Document(id="1", content="Chloroplasts. " * 20, metadata=metadata)
        store, llm = AsyncMock(), AsyncMock()

        async def search(**_):
            self.steps.append("search")
            return [SearchResult(document=document, similarity_score=similarity)]

        async def generate_answer(**_):
            self.steps.append("llm")
            return "An answer.", None

        async def stream(**_):
            self.steps.append("llm")
            yield "An answer."

        store.search, llm.generate_answer, llm.stream = search, generate_answer, stream
        self.service = RAGService(AsyncMock(), store, llm, AsyncMock())

    async def count(self) -> None:
        self.steps.append("count")

    async def run(self, mode: str, before_generate) -> None:
        if mode == "answer":
            await self.service.answer_query(QUERY, before_generate=before_generate)
        else:
            async for _ in self.service.stream_query(QUERY, before_generate=before_generate):
                pass


@pytest.mark.parametrize("mode", ["answer", "stream"])
class TestBeforeGenerate:
    async def test_runs_between_search_and_llm(self, mode):
        pipeline = Pipeline(similarity=0.9)

        await pipeline.run(mode, pipeline.count)

        assert pipeline.steps == ["search", "count", "llm"]

    async def test_is_skipped_without_documents(self, mode):
        pipeline = Pipeline(similarity=0.3)

        with pytest.raises(NoRelevantDocumentsError):
            await pipeline.run(mode, pipeline.count)

        assert pipeline.steps == ["search"]

    async def test_error_stops_the_llm_call(self, mode):
        pipeline = Pipeline(similarity=0.9)
        used_up = AsyncMock(side_effect=DailyQuotaExceededError(20, 20, "2026-12-31T08:00:00"))

        with pytest.raises(DailyQuotaExceededError):
            await pipeline.run(mode, used_up)

        assert pipeline.steps == ["search"]
