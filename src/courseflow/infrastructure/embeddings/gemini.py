"""Gemini embedding client implementing EmbeddingPort.

This module provides async embedding generation using Google's Gemini API.
Implements retry logic and error categorization for production use.
"""

import logging
from typing import cast

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from courseflow.config import settings
from courseflow.domain.exceptions import (
    QuotaExceededError,
    ServiceUnavailableError,
)
from courseflow.domain.exceptions import (
    TimeoutError as CourseFlowTimeoutError,
)
from courseflow.domain.ports import EmbeddingPort
from courseflow.infrastructure.gemini_quota import gemini_quota_error

logger = logging.getLogger(__name__)

_quota_wait = wait_exponential(multiplier=2, min=5, max=60)
_transient_wait = wait_exponential(multiplier=1, min=1, max=10)


def _retry_wait(state: RetryCallState) -> float:
    """Wait longer after a quota error, because the quota resets once per minute."""
    error = state.outcome.exception() if state.outcome else None
    return (_quota_wait if isinstance(error, QuotaExceededError) else _transient_wait)(state)


def _should_retry(error: BaseException) -> bool:
    """Retry temporary failures. A used-up daily quota does not come back within the retries."""
    if isinstance(error, QuotaExceededError):
        return not error.daily
    return isinstance(error, ServiceUnavailableError)


class GeminiEmbeddingClient(EmbeddingPort):
    """Gemini API client for generating text embeddings.

    Uses the text-embedding-004 model to generate 768-dimensional embeddings.
    Implements exponential backoff retry for transient failures.

    Attributes:
        api_key: Google Gemini API key
        base_url: Gemini API base URL
        model: Embedding model name
        client: Async HTTP client
    """

    def __init__(self, api_key: str, model: str = "models/gemini-embedding-001"):
        """Initialize Gemini embedding client.

        Args:
            api_key: Google Gemini API key
            model: Embedding model name (default: models/gemini-embedding-001)
        """
        self.api_key = api_key
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"
        self.model = model
        self.client = httpx.AsyncClient(
            timeout=settings.EMBEDDING_TIMEOUT_SECONDS, headers={"x-goog-api-key": api_key}
        )

    async def close(self) -> None:
        """Close the HTTP client. Call this when shutting down."""
        await self.client.aclose()

    @retry(
        stop=stop_after_attempt(5),
        wait=_retry_wait,
        retry=retry_if_exception(_should_retry),
        reraise=True,
    )
    async def generate_embedding(self, text: str, timeout: int = 10) -> list[float]:
        """Generate embedding vector for text.

        Retries per-minute quota errors, 5xx responses and connection errors with exponential backoff.
        Other 4xx responses (such as an invalid API key) fail immediately.

        Args:
            text: Input text to embed
            timeout: Maximum time to wait for response (seconds)

        Returns:
            768-dimensional embedding vector

        Raises:
            QuotaExceededError: If API quota is exceeded (429)
            CourseFlowTimeoutError: If request times out
            ServiceUnavailableError: If Gemini API is unreachable (5xx)
        """
        url = f"{self.base_url}/{self.model}:embedContent"
        payload = {"content": {"parts": [{"text": text}]}}

        try:
            response = await self.client.post(url, json=payload, timeout=timeout)

            # Check for rate limiting
            if response.status_code == 429:
                logger.warning(f"Gemini embedding quota exceeded: {response.text}")
                raise gemini_quota_error(response.text)

            # Check for service errors
            if response.status_code >= 500:
                raise ServiceUnavailableError(
                    f"Gemini API temporarily unavailable (status {response.status_code})"
                )

            # Raise for other HTTP errors
            response.raise_for_status()

            # Extract embedding from response
            data = response.json()
            embedding = data["embedding"]["values"]
            return cast(list[float], embedding)

        except httpx.TimeoutException as e:
            raise CourseFlowTimeoutError(f"Embedding generation timed out after {timeout}s") from e
        except httpx.RequestError as e:
            raise ServiceUnavailableError(f"Failed to connect to Gemini API: {str(e)}") from e
        except KeyError as e:
            raise ServiceUnavailableError(
                f"Unexpected response format from Gemini API: {str(e)}"
            ) from e
