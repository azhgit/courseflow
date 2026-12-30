"""Tests for quota, rate limiting and admin auth on the fully assembled app.

These go through ``create_app()`` on an empty database on purpose. The earlier tests
exercised QuotaService in isolation and passed while the real app enforced nothing.
"""

import asyncio
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from courseflow.api.dependencies import (
    get_conversation_repository,
    get_evaluation_service,
    get_ingestion_service,
    get_rag_service,
    get_rate_limiter,
)
from courseflow.api.main import create_app
from courseflow.application.quota_service import QuotaService
from courseflow.config import settings
from courseflow.domain.exceptions import (
    DailyQuotaExceededError,
    NoRelevantDocumentsError,
    QuotaExceededError,
    QuotaStorageError,
)
from courseflow.domain.models import Answer, Conversation, RateLimitTracker
from courseflow.infrastructure.quota.sqlite_quota import SQLiteQuotaStore

ADMIN_KEY = "test-admin-key"
QUESTION = {"query": "What is photosynthesis?"}


class FakeRag:
    """Counts generated answers. Like the real service, it finds documents first."""

    def __init__(self) -> None:
        self.calls = 0
        self.searches = 0
        self.has_documents = True

    async def _search(self, before_generate):
        self.searches += 1
        if not self.has_documents:
            raise NoRelevantDocumentsError("none")
        if before_generate:
            await before_generate()

    async def answer_query(self, query, before_generate=None, **_):
        await self._search(before_generate)
        self.calls += 1
        return Answer(query_id=query.id, answer_text="An answer.", sources=[], latency_ms=1)

    async def stream_query(self, before_generate=None, **_):
        await self._search(before_generate)
        self.calls += 1
        yield "An answer.", []


class FakeConversationRepo:
    async def create_conversation(self):
        return Conversation(id=uuid4())

    async def add_turn(self, turn):
        return turn


def open_rpm_guard():
    """A real tracker with a limit high enough to stay out of the way."""
    return RateLimitTracker(max_requests_per_minute=1000, max_requests_per_day=1000)


@pytest.fixture
def rag():
    return FakeRag()


@pytest.fixture
def make_client(tmp_path, monkeypatch, rag):
    """Return a factory that builds the real app on an empty database."""
    clients = []

    def _make(*, client_ip="10.0.0.1", **overrides):
        values = {
            "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'app.db'}",
            "LOCAL_UNLIMITED": False,
            "MOCK_QUERY_MODE": False,
            "EVAL_SCHEDULE_ENABLED": False,
            "QUOTA_HOURLY_LIMIT": 100,
            "QUOTA_DAILY_BUDGET": 100,
            "TRUSTED_PROXY_COUNT": 0,
            "ADMIN_API_KEY": ADMIN_KEY,
            **overrides,
        }
        for name, value in values.items():
            monkeypatch.setattr(settings, name, value)

        app = create_app()
        app.dependency_overrides[get_rag_service] = lambda: rag
        app.dependency_overrides[get_conversation_repository] = FakeConversationRepo
        app.dependency_overrides[get_rate_limiter] = open_rpm_guard
        client = TestClient(app, client=(client_ip, 50000))
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def _events(response):
    return [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]


class TestDailyBudget:
    def test_query_is_rejected_once_budget_is_used(self, make_client, rag):
        client = make_client(QUOTA_DAILY_BUDGET=2)

        statuses = [client.post("/api/v1/query", json=QUESTION).status_code for _ in range(3)]
        rejected = client.post("/api/v1/query", json=QUESTION)

        assert statuses == [200, 200, 429]
        assert rejected.json()["error"]["type"] == "daily_quota_exceeded"
        assert 0 < int(rejected.headers["Retry-After"]) <= 86400
        assert rag.calls == 2

    def test_stream_shares_the_same_budget(self, make_client, rag):
        client = make_client(QUOTA_DAILY_BUDGET=1)

        client.post("/api/v1/query", json=QUESTION)
        events = _events(client.post("/api/v1/query/stream", json=QUESTION))

        assert [e["type"] for e in events] == ["error"]
        assert events[0]["error"] == "daily_quota_exceeded"
        assert rag.calls == 1

    @pytest.mark.parametrize(
        ("daily", "json_type", "stream_type"),
        [
            (True, "daily_quota_exceeded", "daily_quota_exceeded"),
            (False, "quota_exceeded", "rate_limit_exceeded"),
        ],
    )
    def test_gemini_429_names_the_limit(
        self, make_client, rag, monkeypatch, daily, json_type, stream_type
    ):
        """Gemini can reject a request while the app still has budget left."""
        client = make_client()
        error = QuotaExceededError("Clear message.", retry_after=20, daily=daily)

        async def answer_query(*_, **__):
            raise error

        async def stream_query(**_):
            raise error
            yield

        monkeypatch.setattr(rag, "answer_query", answer_query)
        monkeypatch.setattr(rag, "stream_query", stream_query)

        response = client.post("/api/v1/query", json=QUESTION)
        [event] = _events(client.post("/api/v1/query/stream", json=QUESTION))

        assert response.status_code == 429
        assert response.headers["Retry-After"] == "20"
        assert response.json()["error"]["type"] == json_type
        assert (event["error"], event["message"]) == (stream_type, "Clear message.")
        assert (event["retry_after"], event["error_source"]) == (20, "gemini")

    def test_status_endpoint_reports_real_usage(self, make_client):
        client = make_client(QUOTA_DAILY_BUDGET=10)

        client.post("/api/v1/query", json=QUESTION)
        client.post("/api/v1/query/stream", json=QUESTION)

        assert client.get("/api/v1/quota/status").json()["daily"]["used"] == 2

    def test_invalid_query_does_not_use_budget(self, make_client):
        client = make_client()

        assert client.post("/api/v1/query", json={"query": "  "}).status_code == 400
        assert client.get("/api/v1/quota/status").json()["daily"]["used"] == 0

    @pytest.mark.parametrize("path", ["/api/v1/query", "/api/v1/query/stream"])
    def test_question_without_documents_does_not_use_budget(self, make_client, rag, path):
        client = make_client(QUOTA_DAILY_BUDGET=1)
        rag.has_documents = False

        assert "cannot answer" in client.post(path, json=QUESTION).text
        assert client.get("/api/v1/quota/status").json()["daily"]["used"] == 0

        rag.has_documents = True
        assert "An answer." in client.post(path, json=QUESTION).text
        assert client.get("/api/v1/quota/status").json()["daily"]["used"] == 1

    @pytest.mark.parametrize("path", ["/api/v1/query", "/api/v1/query/stream"])
    def test_used_up_budget_stops_before_the_search(self, make_client, rag, path):
        client = make_client(QUOTA_DAILY_BUDGET=1)
        client.post(path, json=QUESTION)

        assert "daily_quota_exceeded" in client.post(path, json=QUESTION).text
        assert rag.searches == 1

    def test_local_unlimited_skips_budget(self, make_client):
        client = make_client(QUOTA_DAILY_BUDGET=1, LOCAL_UNLIMITED=True)

        statuses = [client.post("/api/v1/query", json=QUESTION).status_code for _ in range(3)]

        assert statuses == [200, 200, 200]

    @pytest.mark.parametrize("path", ["/api/v1/query", "/api/v1/query/stream"])
    def test_storage_failure_blocks_the_query(self, make_client, monkeypatch, rag, path):
        async def broken(self, budget):
            raise QuotaStorageError(RuntimeError("disk full"))

        monkeypatch.setattr(SQLiteQuotaStore, "try_consume_daily", broken)
        response = make_client().post(path, json=QUESTION)

        assert "quota_storage_unavailable" in response.text
        assert rag.calls == 0

    async def test_reserve_keeps_the_last_unit(self, tmp_path):
        """The first unit of a day is the edge case: the store has no row to compare with."""
        service = QuotaService(SQLiteQuotaStore(str(tmp_path / "quota.db")), daily_budget=1)

        with pytest.raises(DailyQuotaExceededError):
            await service.consume_daily_budget(reserve=1)

        await service.consume_daily_budget()

    async def test_concurrent_consumption_never_exceeds_budget(self, tmp_path):
        store = SQLiteQuotaStore(str(tmp_path / "quota.db"))
        await store.get_daily_ledger()

        results = await asyncio.gather(*(store.try_consume_daily(5) for _ in range(20)))

        assert sum(results) == 5
        assert (await store.get_daily_ledger()).used == 5


class TestIpRateLimit:
    def test_enforced_on_an_empty_database(self, make_client):
        client = make_client(QUOTA_HOURLY_LIMIT=3)

        statuses = [client.get("/api/v1/demo/examples").status_code for _ in range(4)]

        assert statuses == [200, 200, 200, 429]

    def test_forged_header_does_not_bypass_limit_without_proxy(self, make_client):
        client = make_client(QUOTA_HOURLY_LIMIT=3)

        statuses = [
            client.get(
                "/api/v1/demo/examples",
                headers={"X-Forwarded-For": f"9.9.9.{i}", "X-Real-IP": f"9.9.9.{i}"},
            ).status_code
            for i in range(4)
        ]

        assert statuses == [200, 200, 200, 429]

    def test_forged_header_does_not_bypass_limit_behind_proxy(self, make_client):
        """The proxy appends the address it saw, so only the last entry is trustworthy."""
        client = make_client(QUOTA_HOURLY_LIMIT=3, TRUSTED_PROXY_COUNT=1)

        statuses = [
            client.get(
                "/api/v1/demo/examples", headers={"X-Forwarded-For": f"9.9.9.{i}, 203.0.113.7"}
            ).status_code
            for i in range(4)
        ]

        assert statuses == [200, 200, 200, 429]

    def test_users_behind_proxy_have_separate_limits(self, make_client):
        client = make_client(QUOTA_HOURLY_LIMIT=1, TRUSTED_PROXY_COUNT=1)

        statuses = [
            client.get("/api/v1/demo/examples", headers={"X-Forwarded-For": ip}).status_code
            for ip in ("203.0.113.7", "203.0.113.8", "203.0.113.7")
        ]

        assert statuses == [200, 200, 429]

    def test_limit_survives_restart(self, make_client):
        first = make_client(QUOTA_HOURLY_LIMIT=2)
        assert [first.get("/api/v1/demo/examples").status_code for _ in range(2)] == [200, 200]

        restarted = make_client(QUOTA_HOURLY_LIMIT=2)
        response = restarted.get("/api/v1/demo/examples")

        assert response.status_code == 429
        assert 0 < int(response.headers["Retry-After"]) <= 3600

    def test_health_check_is_exempt(self, make_client):
        client = make_client(QUOTA_HOURLY_LIMIT=1)

        assert all(client.get("/api/v1/health").status_code != 429 for _ in range(3))

    def test_failing_route_runs_only_once(self, make_client):
        client = make_client()
        calls = []

        @client.app.get("/boom")
        async def boom():
            calls.append(1)
            raise RuntimeError("route failed")

        with pytest.raises(RuntimeError, match="route failed"):
            client.get("/boom")

        assert len(calls) == 1


ADMIN_ROUTES = ["/api/v1/ingest", "/api/v1/eval/run", "/api/v1/eval/run/local"]


class TestAdminAuth:
    @pytest.fixture
    def guarded(self, make_client):
        """Client whose admin services fail the test if they are ever reached."""

        class Unreachable:
            def __getattr__(self, name):
                raise AssertionError(f"service reached without a valid key: {name}")

        def _make(**overrides):
            client = make_client(**overrides)
            client.app.dependency_overrides[get_ingestion_service] = Unreachable
            client.app.dependency_overrides[get_evaluation_service] = Unreachable
            return client

        return _make

    @staticmethod
    def _post(client, path, headers=None):
        if path.endswith("/ingest"):
            return client.post(
                path,
                headers=headers,
                files={"file": ("a.md", b"# hi", "text/markdown")},
                data={"metadata": "{}"},
            )
        return client.post(path, headers=headers)

    @pytest.mark.parametrize("path", ADMIN_ROUTES)
    @pytest.mark.parametrize(
        "headers", [None, {"X-Admin-Key": "wrong"}, {"X-Admin-Key": "é".encode()}]
    )
    def test_missing_or_wrong_key_is_rejected(self, guarded, path, headers):
        assert self._post(guarded(), path, headers).status_code == 401

    @pytest.mark.parametrize("path", ADMIN_ROUTES)
    @pytest.mark.parametrize("headers", [None, {"X-Admin-Key": ""}])
    def test_unconfigured_key_keeps_routes_closed(self, guarded, path, headers):
        assert self._post(guarded(ADMIN_API_KEY=""), path, headers).status_code == 503

    def test_correct_key_reaches_the_route(self, guarded):
        """An unsupported extension proves the request got past auth to validation."""
        response = guarded().post(
            "/api/v1/ingest",
            headers={"X-Admin-Key": ADMIN_KEY},
            files={"file": ("a.exe", b"x")},
            data={"metadata": "{}"},
        )

        assert response.status_code == 400
        assert response.json()["error"] == "validation_error"

    def test_public_routes_stay_public(self, guarded):
        client = guarded(ADMIN_API_KEY="")

        assert client.post("/api/v1/query", json=QUESTION).status_code == 200
        assert client.get("/api/v1/documents").status_code == 200
