"""Integration tests for quota enforcement.

Tests daily budget enforcement and status reporting. Per-IP limits are covered by
test_request_protection.py.
"""

import pytest
import pytest_asyncio

from courseflow.application.quota_service import QuotaService
from courseflow.domain.exceptions import DailyQuotaExceededError
from courseflow.infrastructure.quota.in_memory_quota import InMemoryQuotaStore


@pytest_asyncio.fixture
async def quota_store():
    """Fixture: In-memory quota store for testing."""
    return InMemoryQuotaStore()


@pytest_asyncio.fixture
async def quota_service(quota_store):
    """Fixture: Quota service with test limits."""
    service = QuotaService(
        quota_store=quota_store,
        daily_budget=10,  # Low budget for testing
    )
    # Manually set the daily ledger limit to match daily_budget
    ledger = await service.quota_store.get_daily_ledger()
    ledger.limit = 10
    return service


@pytest.mark.asyncio
async def test_daily_budget_enforcement(quota_service):
    """Test that daily budget limit is enforced."""
    # Set budget to 3
    quota_service.daily_budget = 3

    # Use 3 queries
    for _ in range(3):
        await quota_service.consume_daily_budget()

    # 4th should be rejected
    with pytest.raises(DailyQuotaExceededError) as exc_info:
        await quota_service.consume_daily_budget()

    assert exc_info.value.used == 3
    assert exc_info.value.limit == 3
    assert "T" in exc_info.value.reset_at


@pytest.mark.asyncio
async def test_quota_status_accuracy(quota_service):
    """Test that status endpoint returns accurate data."""
    # Use 5 queries
    for _ in range(5):
        await quota_service.consume_daily_budget()

    # Record 2 cache hits
    for _ in range(2):
        await quota_service.increment_cache_hit()

    status = await quota_service.get_quota_status(cached_questions_count=10)

    assert status.daily_used == 5
    assert status.daily_remaining == quota_service.daily_budget - 5
    assert status.quota_warning is False  # 5/10 = 50%
    assert status.cached_questions_count == 10
    # Cache hit rate: 2 hits / (5 + 2) total = 28.57%
    assert 28 < status.cache_hit_rate < 29


@pytest.mark.asyncio
async def test_warning_at_80_percent(quota_service):
    """Test that warning triggers at 80% usage."""
    quota_service.daily_budget = 10

    # Use 8 queries (80%)
    for _ in range(8):
        await quota_service.consume_daily_budget()

    status = await quota_service.get_quota_status()
    assert status.quota_warning is True
    assert status.daily_percentage_used == 80.0


@pytest.mark.asyncio
async def test_cache_hit_rate_calculation():
    """Test cache hit rate is calculated correctly."""
    store = InMemoryQuotaStore()
    service = QuotaService(store)

    # 10 quota requests
    for _ in range(10):
        await service.consume_daily_budget()

    # 5 cache hits
    for _ in range(5):
        await service.increment_cache_hit()

    status = await service.get_quota_status()
    # Hit rate: 5 / (10 + 5) = 33.33%
    assert 33 < status.cache_hit_rate < 34
