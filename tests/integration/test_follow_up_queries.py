"""Both query endpoints rewrite follow-ups, within the Gemini limits."""

import json

import pytest
from fastapi.testclient import TestClient

from courseflow.api.dependencies import get_rag_service, get_rate_limiter
from courseflow.api.main import create_app
from courseflow.config import settings
from courseflow.domain.models import Answer, RateLimitTracker

FIRST = "What is photosynthesis?"
FOLLOW_UP = "Where does it happen?"
STANDALONE = "Where does photosynthesis happen?"


class RecordingRag:
    def __init__(self) -> None:
        self.rewrites = []
        self.searches = []

    async def rewrite_follow_up(self, question, history):
        self.rewrites.append((question, history))
        return STANDALONE

    async def answer_query(self, query, before_generate, **_):
        await before_generate()
        self.searches.append((query.text, query.search_text))
        return Answer(query_id=query.id, answer_text="An answer.", sources=[], latency_ms=1)

    async def stream_query(self, query, before_generate, **_):
        await before_generate()
        self.searches.append((query.text, query.search_text))
        yield "An answer.", []


@pytest.fixture
def rag():
    return RecordingRag()


@pytest.fixture
def make_ask(tmp_path, monkeypatch, rag):
    """Return a factory for ask(path, question, conversation_id) on an empty database."""
    clients = []

    def _make(*, rpm=1000, budget=100):
        for name, value in {
            "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'app.db'}",
            "LOCAL_UNLIMITED": False,
            "MOCK_QUERY_MODE": False,
            "EVAL_SCHEDULE_ENABLED": False,
            "QUOTA_DAILY_BUDGET": budget,
        }.items():
            monkeypatch.setattr(settings, name, value)
        limiter = RateLimitTracker(max_requests_per_minute=rpm)
        app = create_app()
        app.dependency_overrides[get_rag_service] = lambda: rag
        app.dependency_overrides[get_rate_limiter] = lambda: limiter
        client = TestClient(app)
        client.__enter__()
        clients.append(client)

        def ask(path, question, conversation_id=None):
            response = client.post(
                path, json={"query": question, "conversation_id": conversation_id}
            )
            assert response.status_code == 200
            if path.endswith("/stream"):
                events = [
                    json.loads(line[6:])
                    for line in response.text.splitlines()
                    if line.startswith("data: ")
                ]
                assert events[-1]["type"] == "done", events
                return events[-1]["conversation_id"]
            return response.json()["data"]["conversation_id"]

        ask.used_today = lambda: client.get("/api/v1/quota/status").json()["daily"]["used"]
        return ask

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.mark.parametrize("path", ["/api/v1/query", "/api/v1/query/stream"])
class TestFollowUps:
    def test_only_the_follow_up_is_rewritten(self, make_ask, rag, path):
        ask = make_ask()

        ask(path, FOLLOW_UP, ask(path, FIRST))

        assert rag.searches == [(FIRST, None), (FOLLOW_UP, STANDALONE)]
        [(question, history)] = rag.rewrites
        assert question == FOLLOW_UP
        assert history == f"User: {FIRST}\n\nAssistant: An answer."
        assert ask.used_today() == 3  # two answers and one rewrite

    def test_used_up_budget_skips_the_rewrite_not_the_answer(self, make_ask, rag, path):
        ask = make_ask(budget=2)

        ask(path, FOLLOW_UP, ask(path, FIRST))

        assert rag.rewrites == []
        assert rag.searches[-1] == (FOLLOW_UP, None)

    def test_per_minute_limit_skips_the_rewrite_not_the_answer(self, make_ask, rag, path):
        ask = make_ask(rpm=2)

        ask(path, FOLLOW_UP, ask(path, FIRST))

        assert rag.rewrites == []
        assert rag.searches[-1] == (FOLLOW_UP, None)
        assert ask.used_today() == 2
