"""In-memory quota store adapter for testing.

State is lost on restart. SQLiteQuotaStore is the persistent implementation.
"""

from datetime import UTC, datetime

from courseflow.domain.exceptions import QuotaStorageError
from courseflow.domain.models import DailyQuotaLedger
from courseflow.domain.ports import QuotaStorePort


class InMemoryQuotaStore(QuotaStorePort):
    """In-memory quota storage for testing."""

    def __init__(self):
        """Initialize empty quota store."""
        # Daily ledger (ephemeral, reset on startup)
        self.daily_ledger: DailyQuotaLedger | None = None

        # Cache hit tracking (ephemeral)
        self.cache_hits_today: int = 0

    async def get_daily_ledger(self) -> DailyQuotaLedger:
        """Get or create today's quota ledger.

        Returns:
            DailyQuotaLedger for today (creates if missing)
        """
        try:
            if self.daily_ledger is None:
                today = datetime.now(UTC).date().isoformat()
                self.daily_ledger = DailyQuotaLedger(
                    date=today,
                    used=0,
                    limit=300,  # Default, should be from config
                )
            return self.daily_ledger
        except Exception as e:
            raise QuotaStorageError(e) from e

    async def try_consume_daily(self, budget: int) -> bool:
        """Use one unit of today's budget if any is left."""
        ledger = await self.get_daily_ledger()
        if ledger.used >= budget:
            return False
        ledger.increment()
        return True

    async def increment_daily_usage(self) -> None:
        """Increment daily usage by 1.

        Raises:
            QuotaStorageError: If operation fails
        """
        try:
            ledger = await self.get_daily_ledger()
            ledger.increment()
        except QuotaStorageError:
            raise
        except Exception as e:
            raise QuotaStorageError(e) from e

    async def reset_daily_usage(self, new_date: str) -> None:
        """Reset daily usage for a new day.

        Args:
            new_date: ISO 8601 date string (YYYY-MM-DD)

        Raises:
            QuotaStorageError: If operation fails
        """
        try:
            self.daily_ledger = DailyQuotaLedger(
                date=new_date,
                used=0,
                limit=300,
            )
            self.cache_hits_today = 0
        except Exception as e:
            raise QuotaStorageError(e) from e

    async def get_cache_hit_count(self) -> int:
        """Get cache hits for today.

        Returns:
            Number of cache hits recorded today
        """
        try:
            return self.cache_hits_today
        except Exception as e:
            raise QuotaStorageError(e) from e

    async def increment_cache_hit(self) -> None:
        """Record a cache hit.

        Raises:
            QuotaStorageError: If operation fails
        """
        try:
            self.cache_hits_today += 1
        except Exception as e:
            raise QuotaStorageError(e) from e
