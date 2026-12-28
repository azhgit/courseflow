"""Query endpoint for RAG question answering."""

import asyncio
import logging
import math
import re
import statistics
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from courseflow.api.dependencies import (
    get_conversation_repository,
    get_query_repository,
    get_rag_service,
    get_rate_limiter,
    get_token_counter,
)
from courseflow.api.routes.quota import get_quota_service
from courseflow.application.quota_service import QuotaService
from courseflow.application.streaming_conversation_service import StreamingConversationService
from courseflow.application.streaming_service import streaming_metrics
from courseflow.domain.exceptions import (
    ConversationNotFoundError,
    ConversationPersistenceError,
    DailyQuotaExceededError,
    NoRelevantDocumentsError,
    QuotaExceededError,
    QuotaStorageError,
    ServiceUnavailableError,
)
from courseflow.domain.exceptions import (
    TimeoutError as CourseFlowTimeoutError,
)
from courseflow.domain.models import ConversationTurn, Query, SSEEvent, StreamingQuery
from courseflow.infrastructure.streaming.cached_response import stream_cached_answer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["query"])

DOCS_DIR = Path("docs")
_QUERY_STOP_WORDS = {
    "what",
    "which",
    "how",
    "why",
    "when",
    "where",
    "who",
    "tell",
    "about",
    "explain",
    "and",
    "the",
    "for",
    "with",
}


def _normalize_source_path(source: str) -> str | None:
    """Normalize source metadata to a valid docs-relative path (docs/...).

    Returns None when source cannot be resolved to an existing markdown file.
    """
    raw = source.strip().lstrip("/")
    if not raw:
        return None

    docs_root = DOCS_DIR.resolve()

    def _resolve_candidate(rel: str) -> str | None:
        rel_path = Path(rel)
        try:
            full_path = (docs_root / rel_path).resolve()
            full_path.relative_to(docs_root)
        except ValueError:
            return None
        if full_path.is_file() and full_path.suffix.lower() == ".md":
            return f"docs/{full_path.relative_to(docs_root).as_posix()}"
        return None

    candidates: list[str] = []
    if raw.startswith("docs/"):
        candidates.append(raw[len("docs/") :])
    else:
        candidates.append(raw)

    for candidate in candidates:
        normalized = _resolve_candidate(candidate)
        if normalized is not None:
            return normalized

    # Last fallback: bare file name -> uniquely match anywhere under docs/
    if "/" not in raw:
        matches = list(docs_root.rglob(raw))
        md_matches = [m for m in matches if m.is_file() and m.suffix.lower() == ".md"]
        if len(md_matches) == 1:
            return f"docs/{md_matches[0].relative_to(docs_root).as_posix()}"

    return None


def _extract_query_terms(query_text: str) -> set[str]:
    terms = {
        token
        for token in re.findall(r"[a-zA-Z0-9]+", query_text.lower())
        if len(token) >= 4 and token not in _QUERY_STOP_WORDS
    }
    return terms


def _source_matches_query(source_path: str, query_terms: set[str]) -> bool:
    stem = Path(source_path).stem.lower()
    source_tokens = set(re.split(r"[_\-\s]+", stem))
    return bool(source_tokens & query_terms)


def _extract_topic_from_query(query_text: str) -> str:
    """Extract the main topic/subject from a query.

    Returns relevant nouns/subjects from the query, or a generic "this topic"
    if extraction fails.
    """
    # Remove common question words and extract content words
    words = query_text.lower().split()
    stop_words = _QUERY_STOP_WORDS | {"a", "an", "is", "are", "be", "been", "being"}

    content_words = [w for w in words if w not in stop_words and len(w) > 2]

    if content_words:
        # Return first 2 significant words as topic
        topic = " ".join(content_words[:2])
        return topic

    return "this topic"


def _is_local_unlimited() -> bool:
    """Whether local quota/rate limits are disabled for development."""
    from courseflow.config import settings

    return settings.LOCAL_UNLIMITED


def _seconds_until(iso_time: str) -> int:
    """Whole seconds from now until an ISO 8601 time, rounded up."""
    remaining = datetime.fromisoformat(iso_time) - datetime.now(UTC)
    return max(1, math.ceil(remaining.total_seconds()))


def _is_mock_query_mode() -> bool:
    """Whether query responses should be mocked (local development only)."""
    from courseflow.config import settings

    return settings.MOCK_QUERY_MODE


def _build_mock_answer(query_text: str) -> tuple[str, list[str]]:
    """Build deterministic mock answer and sources for frontend development."""
    answer = (
        "[Mock Mode] This is a simulated streaming response for frontend development. "
        f'Your query was: "{query_text}". '
        "You can continue working on layout, source interactions, and error states "
        "without consuming Gemini API quota."
    )
    return answer, [
        "docs/biology/photosynthesis.md",
        "docs/programming/python-async.md",
    ]


# Request/Response schemas
class QueryRequest(BaseModel):
    """Request schema for query endpoint."""

    query: str = Field(..., description="User's question")
    conversation_id: str | None = Field(
        default=None,
        description="Optional conversation ID for multi-turn context (UUID4 format)",
    )
    subject: str | None = Field(
        default=None,
        description="Optional subject filter (e.g., biology, history)",
    )


class SourceInfo(BaseModel):
    """Source document information in response."""

    content: str
    source: str
    subject: str
    similarity_score: float


class QueryResponse(BaseModel):
    """Response schema for successful query."""

    data: dict[str, Any]
    metadata: dict[str, Any]


class ErrorDetail(BaseModel):
    """Error details in error response."""

    type: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Error response schema."""

    error: ErrorDetail


class DemoExamplesResponse(BaseModel):
    """Response schema for frontend demo example questions."""

    examples: list[str]


DEMO_EXAMPLE_QUESTIONS = [
    "What is photosynthesis and how does it convert light energy?",
    "Explain how async/await works in Python",
    "What were the main causes of World War II?",
    "What is matrix multiplication and when is it defined?",
]


@router.get(
    "/demo/examples",
    response_model=DemoExamplesResponse,
    status_code=status.HTTP_200_OK,
)
async def demo_examples_endpoint() -> DemoExamplesResponse:
    """Return curated example questions for the frontend empty state."""
    return DemoExamplesResponse(examples=DEMO_EXAMPLE_QUESTIONS)


@router.post(
    "/query",
    response_model=QueryResponse,
    status_code=status.HTTP_200_OK,
    responses={
        200: {"description": "Successful query response with answer and sources"},
        400: {"description": "Validation error (empty query, too long, etc.)"},
        404: {"description": "No relevant documents found"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "Service unavailable"},
    },
)
async def query_endpoint(
    request: QueryRequest,
    rag_service: Any = Depends(get_rag_service),
    rate_limiter: Any = Depends(get_rate_limiter),
    conversation_repo: Any = Depends(get_conversation_repository),
    token_counter: Any = Depends(get_token_counter),
    quota_service: QuotaService = Depends(get_quota_service),
) -> QueryResponse:
    """Handle POST /api/v1/query requests.

    Accepts a user question, performs RAG retrieval and generation,
    and returns an AI-generated answer with source attribution.
    Supports multi-turn conversations via optional conversation_id.

    Args:
        request: Query request with user's question and optional conversation_id
        rag_service: Injected RAG service dependency
        rate_limiter: Injected rate limiter dependency
        conversation_repo: Injected conversation repository dependency
        token_counter: Injected token counter dependency
        quota_service: Injected quota service (global daily budget)

    Returns:
        JSON response with answer, sources, metadata, and conversation_id

    Raises:
        HTTPException: With appropriate status code for errors
    """
    try:
        query_text = request.query.strip() if request.query is not None else ""
        if not query_text:
            raise ValueError("query must not be empty")
        if len(query_text) > 1000:
            raise ValueError("query must be <= 1000 characters")

        # Create Query model (domain validation)
        query = Query(text=query_text)

        if not _is_local_unlimited():
            allowed, retry_after = rate_limiter.is_allowed()
            if not allowed:
                logger.warning(f"Local rate limit exceeded; retry_after={retry_after}s")
                raise QuotaExceededError(
                    message="Rate limit exceeded (local guard)",
                    retry_after=retry_after,
                )
            await quota_service.consume_daily_budget()

        logger.info(f"Received query: {query.id} - '{query.text[:50]}...'")

        # === CONVERSATION MANAGEMENT ===
        conversation_id: str
        conversation_history: str | None = None

        if request.conversation_id is None:
            # Create new conversation (repository generates UUID and timestamp)
            new_conversation = await conversation_repo.create_conversation()
            conversation_id = str(new_conversation.id)
            logger.info(f"Created new conversation: {conversation_id}")
        else:
            # Validate existing conversation
            conversation_id = request.conversation_id
            exists = await conversation_repo.conversation_exists(conversation_id)
            if not exists:
                logger.warning(f"Conversation not found: {conversation_id}")
                raise ConversationNotFoundError(conversation_id=conversation_id)

            # Fetch conversation history
            turn_history = await conversation_repo.get_history(
                conversation_id=conversation_id,
                max_tokens=2000,  # Budget for history
                max_count=5,  # Last 5 turns
            )
            conversation_history = turn_history.to_llm_context() if turn_history.turns else None
            if conversation_history:
                logger.info(
                    f"Loaded {len(turn_history.turns)} turns "
                    f"({turn_history.total_tokens} tokens) for conversation {conversation_id}"
                )

        # Save user turn before RAG (so we have it even if RAG fails)
        user_turn = ConversationTurn(
            conversation_id=conversation_id,
            role="user",
            content=query_text,
            token_count=token_counter.count_tokens(query_text),
        )
        await conversation_repo.add_turn(user_turn)
        logger.debug(f"Saved user turn ({user_turn.token_count} tokens)")

        # === RAG PIPELINE (with conversation history) ===
        # Execute RAG pipeline with optional subject filtering and conversation history.
        answer = await rag_service.answer_query(
            query,
            subject=request.subject,
            conversation_history=conversation_history,
        )

        # Format sources (deduplicate by document source path, preserve order)
        seen = set()
        unique_answer_sources = []
        for source in answer.sources:
            source_value = getattr(source.document.metadata, "source", None)
            if not source_value:
                continue
            normalized_source = _normalize_source_path(source_value)
            if not normalized_source:
                continue
            key = normalized_source
            if key is None:
                continue
            if key not in seen:
                seen.add(key)
                unique_answer_sources.append((source, normalized_source))

        sources = [
            SourceInfo(
                content=src.document.content[:500],
                source=normalized_source,
                subject=src.document.metadata.subject,
                similarity_score=src.similarity_score,
            )
            for src, normalized_source in unique_answer_sources
        ]

        # Prefer sources whose filename tokens match query terms; fallback to full set if none match.
        query_terms = _extract_query_terms(query_text)
        if query_terms and sources:
            matched_sources = [
                source_info
                for source_info in sources
                if _source_matches_query(source_info.source, query_terms)
            ]
            if matched_sources:
                sources = matched_sources

        # If the answer indicates insufficient information, clear sources
        answer_lower = answer.answer_text.lower()
        negation_phrases = [
            "cannot answer",
            "cannot be answered",
            "cannot provide",
            "do not contain",
            "doesn't contain",
            "no information",
            "unable to answer",
            "not available",
            "not found",
            "not mentioned",
            "not provided",
            "not included",
            "this question cannot",
            "this question is not",
            "answer cannot be found",
            "cannot be answered",
            "insufficient information",
        ]
        if any(phrase in answer_lower for phrase in negation_phrases):
            sources = []

        # Save assistant turn after successful RAG
        assistant_turn = ConversationTurn(
            conversation_id=conversation_id,
            role="assistant",
            content=answer.answer_text,
            token_count=token_counter.count_tokens(answer.answer_text),
        )
        await conversation_repo.add_turn(assistant_turn)
        logger.debug(f"Saved assistant turn ({assistant_turn.token_count} tokens)")

        # Build response
        response_data = {
            "data": {
                "query_id": str(answer.query_id),
                "answer": answer.answer_text,
                "sources": [s.model_dump() for s in sources],
                "conversation_id": conversation_id,  # Include conversation_id in response
            },
            "metadata": {
                "latency_ms": answer.latency_ms,
                "timestamp": answer.timestamp.isoformat(),
            },
        }

        # Include token usage if available
        if answer.token_usage:
            response_data["metadata"]["token_usage"] = {
                "prompt_tokens": answer.token_usage.prompt_tokens,
                "completion_tokens": answer.token_usage.completion_tokens,
                "total_tokens": answer.token_usage.total_tokens,
            }

        logger.info(f"Query {query.id} completed successfully in {answer.latency_ms}ms")

        return QueryResponse(**response_data)

    except NoRelevantDocumentsError as e:
        # Treat "no relevant documents" as a normal (non-error) outcome.
        # Still save assistant turn and return conversation_id.
        # Extract topic from query for personalized response
        topic = _extract_topic_from_query(query_text)
        message = f"I cannot answer that question. The provided documents do not contain information about {topic}."
        logger.info(
            f"No relevant documents for query {query.id}: threshold={e.threshold} max_similarity={e.max_similarity}"
        )

        # Save assistant turn with "no docs found" message
        assistant_turn = ConversationTurn(
            conversation_id=conversation_id,
            role="assistant",
            content=message,
            token_count=token_counter.count_tokens(message),
        )
        await conversation_repo.add_turn(assistant_turn)

        return QueryResponse(
            data={
                "query_id": str(query.id),
                "answer": message,
                "sources": [],
                "conversation_id": conversation_id,
            },
            metadata={
                "latency_ms": 0,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )

    except ConversationNotFoundError as e:
        logger.warning(f"Conversation not found: {e.conversation_id}")
        error_response = ErrorResponse(
            error=ErrorDetail(
                type="conversation_not_found",
                message=str(e),  # Use exception's built-in message
                details={"conversation_id": e.conversation_id},
            )
        )
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=error_response.model_dump(),
        )

    except ConversationPersistenceError as e:
        logger.error(f"Conversation persistence error: {e.reason}")
        error_response = ErrorResponse(
            error=ErrorDetail(
                type="conversation_persistence_error",
                message="Failed to save conversation data. Please try again.",
                details={"reason": e.reason},
            )
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=error_response.model_dump(),
        )

    except DailyQuotaExceededError as e:
        logger.warning(f"Daily budget exhausted: {e}")
        error_response = ErrorResponse(
            error=ErrorDetail(
                type="daily_quota_exceeded",
                message=str(e),
                details={"limit": e.limit, "reset_at": e.reset_at},
            )
        )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content=error_response.model_dump(),
            headers={"Retry-After": str(_seconds_until(e.reset_at))},
        )

    except QuotaStorageError as e:
        # Fail closed: without a working counter the daily budget cannot be guaranteed.
        logger.error(f"Quota storage unavailable: {e}")
        error_response = ErrorResponse(
            error=ErrorDetail(
                type="quota_storage_unavailable",
                message="Quota storage is temporarily unavailable. Please try again.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=error_response.model_dump(),
        )

    except QuotaExceededError as e:
        logger.error(f"Quota exceeded: {e.message}")
        source = "local_guard" if "local guard" in e.message.lower() else "gemini"
        error_response = ErrorResponse(
            error=ErrorDetail(
                type="quota_exceeded",
                message=e.message,
                details={"retry_after": e.retry_after, "source": source},
            )
        )
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content=error_response.model_dump(),
            headers={"Retry-After": str(e.retry_after)},
        )

    except ServiceUnavailableError as e:
        logger.error(f"Service unavailable: {e.message}")
        # Even for service errors, return user-friendly message with 200 status
        topic = _extract_topic_from_query(query_text)
        message = f"I cannot answer that question. The provided documents do not contain information about {topic}."

        try:
            assistant_turn = ConversationTurn(
                conversation_id=conversation_id,
                role="assistant",
                content=message,
                token_count=token_counter.count_tokens(message),
            )
            await conversation_repo.add_turn(assistant_turn)
        except Exception as save_error:
            logger.warning(f"Could not save assistant turn: {save_error}")

        return QueryResponse(
            data={
                "query_id": str(query.id),
                "answer": message,
                "sources": [],
                "conversation_id": conversation_id,
            },
            metadata={
                "latency_ms": 0,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )

    except HTTPException:
        # Preserve explicit HTTP errors (e.g., manual 400 validation)
        raise

    except ValueError as e:
        # Validation errors from Pydantic
        logger.warning(f"Validation error: {e}")
        error_response = ErrorResponse(
            error=ErrorDetail(
                type="validation_error",
                message=str(e),
            )
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=error_response.model_dump(),
        )

    except Exception as e:
        logger.exception(f"Unexpected error processing query: {e}")
        # Return friendly message instead of error for unexpected failures
        topic = _extract_topic_from_query(query_text)
        message = f"I cannot answer that question. The provided documents do not contain information about {topic}."

        # Try to save assistant turn, but don't fail if it doesn't work
        try:
            assistant_turn = ConversationTurn(
                conversation_id=conversation_id,
                role="assistant",
                content=message,
                token_count=token_counter.count_tokens(message),
            )
            await conversation_repo.add_turn(assistant_turn)
        except Exception as save_error:
            logger.warning(f"Could not save assistant turn: {save_error}")

        return QueryResponse(
            data={
                "query_id": str(query.id),
                "answer": message,
                "sources": [],
                "conversation_id": conversation_id,
            },
            metadata={
                "latency_ms": 0,
                "timestamp": datetime.now(UTC).isoformat(),
            },
        )


@router.post(
    "/query/stream",
    response_class=StreamingResponse,
    status_code=status.HTTP_200_OK,
    responses={
        200: {"description": "Server-Sent Events stream with answer chunks"},
        400: {"description": "Validation error (empty query, too long, etc.)"},
        404: {"description": "No relevant documents found"},
        429: {"description": "Rate limit exceeded"},
        503: {"description": "Service unavailable"},
    },
)
async def stream_query_endpoint(
    request: QueryRequest,
    rag_service: Any = Depends(get_rag_service),
    rate_limiter: Any = Depends(get_rate_limiter),
    conversation_repo: Any = Depends(get_conversation_repository),
    quota_service: QuotaService = Depends(get_quota_service),
) -> StreamingResponse:
    """Handle POST /api/v1/query/stream requests.

    Accepts a user question and streams answer chunks via Server-Sent Events (SSE).
    Events include: chunk, sources, done, error.
    Supports multi-turn conversations via optional conversation_id.

    Args:
        request: Query request with user's question and optional conversation_id
        rag_service: Injected RAG service dependency
        rate_limiter: Injected rate limiter dependency
        conversation_repo: Injected conversation repository dependency
        quota_service: Injected quota service (global daily budget)

    Returns:
        SSE stream with answer chunks and metadata

    Raises:
        HTTPException: With appropriate status code for errors (as SSE events)
    """

    query_text = request.query.strip() if request.query is not None else ""
    if not query_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="query must not be empty"
        )
    if len(query_text) > 1000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="query must be <= 1000 characters",
        )

    async def generate_sse_stream() -> AsyncGenerator[str, None]:
        """Generator function that yields SSE-formatted events."""
        request_started = datetime.now(UTC)
        try:
            streaming_query = StreamingQuery(
                query=query_text, conversation_id=request.conversation_id
            )
            request_id = str(Query(text=streaming_query.query).id)
            logger.info(
                "stream.start request_id=%s conversation_id=%s",
                request_id,
                streaming_query.conversation_id,
            )
            streaming_metrics.query_count += 1

            if not _is_local_unlimited():
                allowed, retry_after = rate_limiter.is_allowed()
                if not allowed:
                    yield SSEEvent(
                        type="error",
                        error="rate_limit_exceeded",
                        message=f"Rate limit exceeded. Retry after {retry_after}s.",
                        retry_after=retry_after,
                        error_source="local_guard",
                    ).to_sse()
                    return
                if not _is_mock_query_mode():  # mock answers never reach Gemini
                    await quota_service.consume_daily_budget()

            conversation_id: str | None = streaming_query.conversation_id
            conversation_history: str | None = None
            if conversation_id is not None:
                exists = await conversation_repo.conversation_exists(conversation_id)
                if not exists:
                    yield SSEEvent.failure(
                        error="conversation_not_found",
                        message=f"Conversation {conversation_id} not found",
                    ).to_sse()
                    return
                turn_history = await conversation_repo.get_history(
                    conversation_id=conversation_id,
                    max_tokens=2000,
                    max_count=5,
                )
                conversation_history = turn_history.to_llm_context() if turn_history.turns else None

            if _is_mock_query_mode():
                if conversation_id is None:
                    conversation_id = str((await conversation_repo.create_conversation()).id)

                mock_answer, mock_sources = _build_mock_answer(streaming_query.query)
                async for chunk in stream_cached_answer(
                    mock_answer,
                    delay_ms=5,
                ):
                    yield chunk

                yield SSEEvent.with_sources(
                    sources=mock_sources,
                    retrieval_count=len(mock_sources),
                ).to_sse()
                yield SSEEvent.done(
                    conversation_id=conversation_id,
                    token_count=len(mock_answer.split()),
                ).to_sse()
                streaming_metrics.success_count += 1
                return

            all_chunks: list[str] = []
            all_sources: list[str] = []
            _all_sources_set: set[str] = set()
            first_chunk_at: datetime | None = None

            async for chunk_text, source_names in rag_service.stream_query(
                query=Query(text=streaming_query.query),
                subject=request.subject,
                conversation_history=conversation_history,
            ):
                yield SSEEvent.chunk(chunk_text).to_sse()
                all_chunks.append(chunk_text)
                if first_chunk_at is None:
                    first_chunk_at = datetime.now(UTC)
                    first_ms = int((first_chunk_at - request_started).total_seconds() * 1000)
                    streaming_metrics.observe_first_token_latency(first_ms)
                if source_names:
                    # source_names may be a list of source paths; append unique ones preserving order
                    for name in source_names:
                        normalized = _normalize_source_path(name)
                        if normalized and normalized not in _all_sources_set:
                            _all_sources_set.add(normalized)
                            all_sources.append(normalized)

            if conversation_id is None:
                conversation_id = str((await conversation_repo.create_conversation()).id)

            query_terms = _extract_query_terms(query_text)
            if query_terms and all_sources:
                matched_sources = [
                    source for source in all_sources if _source_matches_query(source, query_terms)
                ]
                if matched_sources:
                    all_sources = matched_sources

            # If the answer indicates insufficient information, clear sources
            full_response = "".join(all_chunks)
            answer_lower = full_response.lower()
            negation_phrases = [
                "cannot answer",
                "cannot be answered",
                "cannot provide",
                "do not contain",
                "doesn't contain",
                "no information",
                "unable to answer",
                "not available",
                "not found",
                "not mentioned",
                "not provided",
                "not included",
                "this question cannot",
                "this question is not",
                "answer cannot be found",
                "insufficient information",
            ]
            if any(phrase in answer_lower for phrase in negation_phrases):
                all_sources = []

            yield SSEEvent.with_sources(
                sources=all_sources,
                retrieval_count=len(all_sources),
            ).to_sse()

            token_count = len(full_response.split())
            yield SSEEvent.done(conversation_id=conversation_id, token_count=token_count).to_sse()
            streaming_metrics.success_count += 1

            persistence_service = StreamingConversationService(conversation_repo)
            asyncio.create_task(
                persistence_service.save_streaming_turn(
                    query=streaming_query.query,
                    chunks=all_chunks,
                    conversation_id=conversation_id,
                    token_count=token_count,
                )
            )

        except NoRelevantDocumentsError:
            streaming_metrics.error_count += 1
            topic = _extract_topic_from_query(streaming_query.query)
            message = f"I cannot answer that question. The provided documents do not contain information about {topic}."
            yield SSEEvent.failure(
                error="no_relevant_documents",
                message=message,
            ).to_sse()
        except DailyQuotaExceededError as e:
            streaming_metrics.error_count += 1
            logger.warning(f"Daily budget exhausted: {e}")
            yield SSEEvent(
                type="error",
                error="daily_quota_exceeded",
                message=str(e),
                retry_after=_seconds_until(e.reset_at),
                error_source="local_guard",
            ).to_sse()
        except QuotaStorageError as e:
            streaming_metrics.error_count += 1
            logger.error(f"Quota storage unavailable: {e}")
            yield SSEEvent.failure(
                error="quota_storage_unavailable",
                message="Quota storage is temporarily unavailable. Please try again.",
            ).to_sse()
        except QuotaExceededError as e:
            streaming_metrics.error_count += 1
            error_source = "local_guard" if "local guard" in e.message.lower() else "gemini"
            yield SSEEvent(
                type="error",
                error="rate_limit_exceeded",
                message=e.message,
                retry_after=e.retry_after,
                error_source=error_source,
            ).to_sse()
        except (CourseFlowTimeoutError, TimeoutError):
            streaming_metrics.timeout_count += 1
            yield SSEEvent.failure(
                error="stream_timeout",
                message="Response generation timeout. Maximum streaming duration is 30 seconds.",
            ).to_sse()
        except ServiceUnavailableError:
            streaming_metrics.error_count += 1
            topic = _extract_topic_from_query(streaming_query.query)
            message = f"I cannot answer that question. The provided documents do not contain information about {topic}."
            yield SSEEvent.failure(
                error="service_unavailable",
                message=message,
            ).to_sse()
        except Exception:
            streaming_metrics.error_count += 1
            topic = _extract_topic_from_query(streaming_query.query)
            message = f"I cannot answer that question. The provided documents do not contain information about {topic}."
            yield SSEEvent.failure(
                error="internal_error",
                message=message,
            ).to_sse()

    return StreamingResponse(
        generate_sse_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/metrics")
async def metrics_endpoint(
    query_repo: Any = Depends(get_query_repository),
    rate_limiter: Any = Depends(get_rate_limiter),
) -> dict[str, Any]:
    """Expose aggregate query metrics in JSON format."""
    async with aiosqlite.connect(query_repo.db_path) as db:
        cursor = await db.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN error_type IS NULL THEN 1 ELSE 0 END) AS success,
                SUM(CASE WHEN error_type IS NOT NULL THEN 1 ELSE 0 END) AS errors,
                SUM(CASE WHEN error_type IN ('quota_exceeded', 'rate_limit_exceeded') THEN 1 ELSE 0 END) AS rate_limited
            FROM queries
            """
        )
        totals = await cursor.fetchone()

        latency_cursor = await db.execute(
            "SELECT latency_ms FROM queries WHERE latency_ms IS NOT NULL ORDER BY created_at DESC LIMIT 2000"
        )
        latencies = [row[0] for row in await latency_cursor.fetchall()]

        token_cursor = await db.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN date(created_at) = date('now') THEN total_tokens ELSE 0 END), 0) AS consumed_today,
                COALESCE(SUM(total_tokens), 0) AS consumed_total
            FROM queries
            """
        )
        token_totals = await token_cursor.fetchone()

        today_cursor = await db.execute(
            "SELECT COUNT(*) FROM queries WHERE date(created_at) = date('now')"
        )
        requests_today = (await today_cursor.fetchone())[0]

    query_total = int(totals[0] or 0)
    success_total = int(totals[1] or 0)
    error_total = int(totals[2] or 0)
    rate_limited_total = int(totals[3] or 0)

    if latencies:
        avg_latency = statistics.mean(latencies)
        if len(latencies) == 1:
            p50 = p95 = p99 = float(latencies[0])
        else:
            quantiles = statistics.quantiles(latencies, n=100, method="inclusive")
            p50 = quantiles[49]
            p95 = quantiles[94]
            p99 = quantiles[98]
    else:
        avg_latency = p50 = p95 = p99 = 0.0

    consumed_today = int(token_totals[0] or 0)
    consumed_total = int(token_totals[1] or 0)
    avg_per_query = (consumed_total / query_total) if query_total else 0.0

    now = datetime.now(UTC)
    cutoff = now.timestamp() - rate_limiter.window_seconds
    requests_last_minute = sum(
        1 for ts in rate_limiter.request_timestamps if ts.timestamp() >= cutoff
    )
    daily_limit = int(rate_limiter.max_requests_per_day)
    requests_remaining_today = max(daily_limit - requests_today, 0)

    return {
        "success": True,
        "data": {
            "queries": {
                "total": query_total,
                "success": success_total,
                "errors": error_total,
                "rate_limited": rate_limited_total,
            },
            "latency": {
                "avg_ms": round(avg_latency, 2),
                "p50_ms": round(p50, 2),
                "p95_ms": round(p95, 2),
                "p99_ms": round(p99, 2),
            },
            "tokens": {
                "consumed_today": consumed_today,
                "consumed_total": consumed_total,
                "avg_per_query": round(avg_per_query, 2),
            },
            "quota": {
                "requests_last_minute": requests_last_minute,
                "requests_remaining_today": requests_remaining_today,
                "daily_limit": daily_limit,
                "warning_threshold_reached": requests_today >= int(daily_limit * 0.9),
            },
            "retrieval": {
                "avg_top1_score": 0.0,
                "avg_chunks_retrieved": 0.0,
            },
            "streaming": {
                "queries_total": streaming_metrics.query_count,
                "errors_total": streaming_metrics.error_count,
                "first_token_avg_ms": round(streaming_metrics.first_token_avg_ms(), 2),
            },
        },
    }
