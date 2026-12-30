"""Quota enforcement service (application layer).

Enforces the global daily budget and reports quota status. Per-IP hourly limits are
handled by RateLimitMiddleware.
"""

from datetime import UTC, datetime

from courseflow.domain.exceptions import (
    DailyQuotaExceededError,
    QuotaStorageError,
)
from courseflow.domain.models import QuotaStatus
from courseflow.domain.ports import QuotaStorePort
from courseflow.domain.quota_day import next_quota_reset


class QuotaService:
    """Service for quota enforcement and monitoring.

    Handles:
    - Daily budget enforcement
    - Quota status aggregation
    """

    def __init__(
        self,
        quota_store: QuotaStorePort,
        daily_budget: int = 20,
    ):
        """Initialize quota service.

        Args:
            quota_store: Persistence adapter (QuotaStorePort)
            daily_budget: Global daily budget (default 20)
        """
        self.quota_store = quota_store
        self.daily_budget = daily_budget

    async def ensure_daily_budget(self) -> None:
        """Check that budget is left, without using it.

        This stops a request early. Only consume_daily_budget() enforces the limit.

        Raises:
            DailyQuotaExceededError: If the daily budget is used up
            QuotaStorageError: If quota storage is unavailable
        """
        if (await self.quota_store.get_daily_ledger()).used >= self.daily_budget:
            raise self._budget_used_up()

    async def consume_daily_budget(self, reserve: int = 0) -> None:
        """Use one unit of the global daily budget. Call this right before calling Gemini.

        Args:
            reserve: Units that must stay available after this call

        Raises:
            DailyQuotaExceededError: If the daily budget is used up
            QuotaStorageError: If quota storage is unavailable
        """
        available = self.daily_budget - reserve
        # The store always accepts the first unit of a day, so check for zero here.
        if available <= 0 or not await self.quota_store.try_consume_daily(available):
            raise self._budget_used_up()

    def _budget_used_up(self) -> DailyQuotaExceededError:
        return DailyQuotaExceededError(
            self.daily_budget, self.daily_budget, next_quota_reset().isoformat()
        )

    async def increment_cache_hit(self) -> None:
        """Record cache hit (bypasses quota but counted for metrics).

        Raises:
            QuotaStorageError: If quota storage unavailable
        """
        try:
            await self.quota_store.increment_cache_hit()
        except QuotaStorageError:
            raise
        except Exception as e:
            raise QuotaStorageError(e) from e

    async def get_quota_status(self, cached_questions_count: int = 10) -> QuotaStatus:
        """Get current quota status for endpoint response.

        Args:
            cached_questions_count: Number of demo questions cached (default 10)

        Returns:
            QuotaStatus value object with current state

        Raises:
            QuotaStorageError: If quota storage unavailable
        """
        try:
            ledger = await self.quota_store.get_daily_ledger()
            cache_hits = await self.quota_store.get_cache_hit_count()

            # Calculate cache hit rate (hits / total queries)
            total_queries = ledger.used + cache_hits
            hit_rate = (cache_hits / total_queries * 100) if total_queries > 0 else 0.0
            daily_remaining = max(0, self.daily_budget - ledger.used)
            daily_percentage = (
                (ledger.used / self.daily_budget) * 100 if self.daily_budget > 0 else 0.0
            )
            quota_warning = daily_percentage >= 80.0

            return QuotaStatus(
                daily_used=ledger.used,
                daily_limit=self.daily_budget,
                daily_remaining=daily_remaining,
                daily_percentage_used=daily_percentage,
                daily_reset_at=next_quota_reset().isoformat(),
                quota_warning=quota_warning,
                cached_questions_count=cached_questions_count,
                cache_hit_rate=hit_rate,
                current_time=datetime.now(UTC).isoformat(),
            )
        except QuotaStorageError:
            raise
        except Exception as e:
            raise QuotaStorageError(e) from e
