"""Both query endpoints cite the documents the answer was based on, most relevant first."""

import json

import pytest
from fastapi.testclient import TestClient

from courseflow.api.dependencies import get_rag_service
from courseflow.api.main import create_app
from courseflow.domain.models import Answer, Document, DocumentMetadata, SearchResult, TokenUsage

QUESTION = "What were the main causes of World War II?"
RETRIEVED = ["docs/history/wwii.md", "docs/scraped/World_War_I.md"]


class StubRagService:
    async def answer_query(self, query, subject=None, conversation_history=None, **_):
        return Answer(
            query_id=query.id,
            answer_text="The Treaty of Versailles.",
            sources=[
                SearchResult(
                    document=Document(
                        id=source,
                        content="x" * 200,
                        metadata=DocumentMetadata(
                            source=source, subject="history", chunk_index=0, total_chunks=1
                        ),
                    ),
                    similarity_score=0.7,
                    rank=rank,
                )
                for rank, source in enumerate(RETRIEVED, start=1)
            ],
            latency_ms=1,
            token_usage=TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    async def stream_query(self, query, subject=None, conversation_history=None, **_):
        yield "The Treaty of Versailles.", RETRIEVED


@pytest.fixture
def client():
    app = create_app()
    app.dependency_overrides[get_rag_service] = StubRagService
    with TestClient(app) as test_client:
        yield test_client


def test_query_cites_every_retrieved_document(client):
    response = client.post("/api/v1/query", json={"query": QUESTION})

    assert [s["source"] for s in response.json()["data"]["sources"]] == RETRIEVED


def test_stream_cites_every_retrieved_document(client):
    response = client.post("/api/v1/query/stream", json={"query": QUESTION})

    events = [json.loads(line[6:]) for line in response.text.splitlines() if line[:6] == "data: "]
    assert next(e for e in events if e["type"] == "sources")["sources"] == RETRIEVED
