"""RAG (Retrieval-Augmented Generation) service implementation."""

import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable

from courseflow.application.document_filters import filter_development_docs
from courseflow.domain.exceptions import NoRelevantDocumentsError
from courseflow.domain.models import Answer, Query, SearchResult
from courseflow.domain.ports import (
    EmbeddingPort,
    LLMPort,
    QueryRepositoryPort,
    VectorStorePort,
)

logger = logging.getLogger(__name__)


class RAGService:
    """Orchestrates RAG query pipeline: embed → search → generate → log.

    This service implements the core RAG workflow:
    1. Generate embedding for user query
    2. Search vector store for similar documents
    3. Filter results by similarity threshold
    4. Generate answer using LLM with retrieved context
    5. Log query and response to repository
    """

    def __init__(
        self,
        embedding_port: EmbeddingPort,
        vector_store: VectorStorePort,
        llm_port: LLMPort,
        query_repo: QueryRepositoryPort,
        similarity_threshold: float = 0.5,
        top_k: int = 3,
    ):
        """Initialize RAG service with dependencies.

        Args:
            embedding_port: Client for generating query embeddings
            vector_store: Vector database for similarity search
            llm_port: LLM client for answer generation
            query_repo: Repository for logging queries
            similarity_threshold: Minimum similarity score (0.5 default)
            top_k: Number of documents to retrieve (3 default)
        """
        self.embedding_port = embedding_port
        self.vector_store = vector_store
        self.llm_port = llm_port
        self.query_repo = query_repo
        self.similarity_threshold = similarity_threshold
        self.top_k = top_k

        logger.info(f"Initialized RAG service with threshold={similarity_threshold}, k={top_k}")

    async def rewrite_follow_up(self, question: str, history: str) -> str:
        """Turn a follow-up such as "Where does it happen?" into a searchable question.

        Falls back to the original question, so a failed rewrite never fails the request.

        Args:
            question: The user's latest question
            history: Formatted conversation history

        Returns:
            Standalone question for retrieval
        """
        try:
            rewritten = await self.llm_port.rewrite_question(question, history)
        except Exception as e:
            logger.warning(f"Follow-up rewrite failed, searching with the original: {e!r}")
            return question

        # An empty or very long reply is not a question.
        if not rewritten or len(rewritten) > 1000:
            logger.warning(f"Ignored unusable follow-up rewrite ({len(rewritten)} chars)")
            return question

        logger.info(f"Follow-up rewritten for search: '{question}' -> '{rewritten}'")
        return rewritten

    async def answer_query(
        self,
        query: Query,
        subject: str | None = None,
        conversation_history: str | None = None,
        before_generate: Callable[[], Awaitable[None]] | None = None,
    ) -> Answer:
        """Execute RAG pipeline to answer user query.

        Pipeline stages:
        1. Validate query (done by Pydantic model)
        2. Generate embedding for query text
        3. Search vector store for top-k similar documents
        4. Filter results by similarity threshold
        5. Generate answer using LLM with context (including conversation history)
        6. Log query and response
        7. Return Answer with sources and metadata

        Args:
            query: User's question (validated Query model)
            subject: Optional subject filter for retrieval
            conversation_history: Optional formatted conversation history for multi-turn context
            before_generate: Awaited after documents are found, right before the LLM call.
                An exception from it stops the query.

        Returns:
            Answer with generated text, sources, and metadata

        Raises:
            NoRelevantDocumentsError: When no documents meet similarity threshold
            QuotaExceededError: When LLM quota is exceeded
            ServiceUnavailableError: When services are unavailable
        """
        start_time = time.time()

        logger.info(f"Processing query: {query.id} - '{query.text}'")

        # Stage 1: Generate embedding
        embedding_start = time.time()
        query_embedding = await self.embedding_port.generate_embedding(
            query.search_text or query.text
        )
        embedding_time_ms = int((time.time() - embedding_start) * 1000)
        logger.debug(f"Query embedding generated in {embedding_time_ms}ms")

        # Stage 2: Search vector store (fetch more candidates for filtering)
        search_start = time.time()
        search_results = await self.vector_store.search(
            query_embedding=query_embedding,
            k=max(self.top_k * 2, 6),  # Fetch more candidates to account for filtering
            threshold=0.0,  # Threshold is applied below, so the best score can be logged
            subject=subject,
        )
        search_time_ms = int((time.time() - search_start) * 1000)
        logger.debug(
            f"Vector search completed in {search_time_ms}ms, found {len(search_results)} results"
        )

        # Stage 3: Filter out development/internal documents
        user_facing_results = filter_development_docs(search_results)
        logger.debug(
            f"After filtering development docs: {len(user_facing_results)} results "
            f"(removed {len(search_results) - len(user_facing_results)})"
        )

        # Stage 4: Filter by threshold (on user-facing results only)
        filtered_results = self._filter_by_threshold(user_facing_results)

        if not filtered_results:
            max_similarity = (
                max([r.similarity_score for r in user_facing_results])
                if user_facing_results
                else 0.0
            )
            logger.warning(
                f"No relevant user-facing documents found for query {query.id}. "
                f"Max similarity: {max_similarity:.3f}, threshold: {self.similarity_threshold}"
            )
            raise NoRelevantDocumentsError(
                message=(
                    "No relevant information found in knowledge base "
                    f"(threshold={self.similarity_threshold})"
                ),
                threshold=self.similarity_threshold,
                max_similarity=max_similarity,
            )

        logger.info(
            f"Found {len(filtered_results)} relevant documents "
            f"(threshold: {self.similarity_threshold})"
        )

        # Log similarity scores
        for i, result in enumerate(filtered_results):
            logger.debug(
                f"  [{i + 1}] {result.document.metadata.source}: "
                f"score={result.similarity_score:.3f}"
            )

        if before_generate:
            await before_generate()

        # Stage 4: Generate answer using LLM
        llm_start = time.time()

        # IMPORTANT: Only pass plain text context to the LLM.
        # Passing Document objects will stringify the full Pydantic repr (including embeddings),
        # exploding prompt size and latency.
        context_snippets = [
            f"Source: {r.document.metadata.source}\n\n{r.document.content}"
            for r in filtered_results
        ]

        # Prepend conversation history if provided (for multi-turn context)
        if conversation_history:
            context_snippets.insert(0, f"Conversation History:\n{conversation_history}\n")
            logger.debug("Included conversation history in prompt context")

        answer_text, token_usage = await self.llm_port.generate_answer(
            query=query.text,
            context=context_snippets,
        )
        llm_time_ms = int((time.time() - llm_start) * 1000)
        logger.debug(f"LLM generation completed in {llm_time_ms}ms")

        # Calculate total latency
        total_latency_ms = int((time.time() - start_time) * 1000)

        # Log performance breakdown
        logger.info(
            f"Query {query.id} completed in {total_latency_ms}ms "
            f"(embed: {embedding_time_ms}ms, search: {search_time_ms}ms, "
            f"llm: {llm_time_ms}ms)"
        )

        # Stage 5: Log query to repository
        try:
            await self.query_repo.save_query(
                query_id=str(query.id),
                query_text=query.text,
                answer_text=answer_text,
                latency_ms=total_latency_ms,
                token_usage=token_usage,
            )
        except Exception as e:
            logger.error(f"Failed to log query: {e}")
            # Don't fail the request if logging fails

        # Stage 6: Build and return Answer
        answer = Answer(
            query_id=query.id,
            answer_text=answer_text,
            sources=filtered_results,
            latency_ms=total_latency_ms,
            token_usage=token_usage,
        )

        return answer

    async def stream_query(
        self,
        query: Query,
        subject: str | None = None,
        conversation_history: str | None = None,
        before_generate: Callable[[], Awaitable[None]] | None = None,
    ) -> AsyncGenerator[tuple[str, list[str]], None]:
        """Execute RAG pipeline streaming answer chunks.

        Follows same retrieval pipeline as answer_query() but yields LLM chunks
        as they arrive instead of waiting for complete response.

        Pipeline stages:
        1. Validate query (done by Pydantic model)
        2. Generate embedding for query text
        3. Search vector store for top-k similar documents
        4. Filter results by similarity threshold
        5. Stream answer chunks using LLM with context
        6. Yield (chunk_text, source_names) tuples
        7. Log query after streaming completes

        Args:
            query: User's question (validated Query model)
            subject: Optional subject filter for retrieval
            conversation_history: Optional formatted conversation history for multi-turn context
            before_generate: Awaited after documents are found, right before the LLM call.
                An exception from it stops the query.

        Yields:
            Tuple of (text_chunk, source_names) as streaming progresses

        Raises:
            NoRelevantDocumentsError: When no documents meet similarity threshold
            QuotaExceededError: When LLM quota is exceeded
            ServiceUnavailableError: When services are unavailable
        """
        start_time = time.time()

        logger.info(f"Starting streaming for query: {query.id} - '{query.text}'")

        # Stage 1: Generate embedding
        embedding_start = time.time()
        query_embedding = await self.embedding_port.generate_embedding(
            query.search_text or query.text
        )
        embedding_time_ms = int((time.time() - embedding_start) * 1000)
        logger.debug(f"Query embedding generated in {embedding_time_ms}ms")

        # Stage 2: Search vector store (fetch more candidates for filtering)
        search_start = time.time()
        search_results = await self.vector_store.search(
            query_embedding=query_embedding,
            k=max(self.top_k * 2, 6),  # Fetch more candidates to account for filtering
            threshold=0.0,  # Threshold is applied below, so the best score can be logged
            subject=subject,
        )
        search_time_ms = int((time.time() - search_start) * 1000)
        logger.debug(
            f"Vector search completed in {search_time_ms}ms, found {len(search_results)} results"
        )

        # Stage 3: Filter out development/internal documents
        user_facing_results = filter_development_docs(search_results)
        logger.debug(
            f"After filtering development docs: {len(user_facing_results)} results "
            f"(removed {len(search_results) - len(user_facing_results)})"
        )

        # Stage 4: Filter by threshold (on user-facing results only)
        filtered_results = self._filter_by_threshold(user_facing_results)

        if not filtered_results:
            max_similarity = (
                max([r.similarity_score for r in user_facing_results])
                if user_facing_results
                else 0.0
            )
            logger.warning(
                f"No relevant user-facing documents for streaming query {query.id}. "
                f"Max similarity: {max_similarity:.3f}, threshold: {self.similarity_threshold}"
            )
            raise NoRelevantDocumentsError(
                message=(
                    "No relevant information found in knowledge base "
                    f"(threshold={self.similarity_threshold})"
                ),
                threshold=self.similarity_threshold,
                max_similarity=max_similarity,
            )

        logger.info(
            f"Found {len(filtered_results)} relevant documents for streaming "
            f"(threshold: {self.similarity_threshold})"
        )

        # Extract source names for yielding
        source_names = [r.document.metadata.source for r in filtered_results]

        # Log similarity scores
        for i, result in enumerate(filtered_results):
            logger.debug(
                f"  [{i + 1}] {result.document.metadata.source}: "
                f"score={result.similarity_score:.3f}"
            )

        if before_generate:
            await before_generate()

        # Stage 4: Stream answer using LLM
        llm_start = time.time()

        # Prepare context (same as answer_query)
        context_snippets = [
            f"Source: {r.document.metadata.source}\n\n{r.document.content}"
            for r in filtered_results
        ]

        # Prepend conversation history if provided
        if conversation_history:
            context_snippets.insert(0, f"Conversation History:\n{conversation_history}\n")
            logger.debug("Included conversation history in streaming context")

        # Stream chunks from LLM
        full_response = ""
        chunk_count = 0

        async for chunk in self.llm_port.stream(
            query=query.text,
            context=context_snippets,
        ):
            full_response += chunk
            chunk_count += 1
            yield (chunk, source_names)
            logger.debug(f"Streamed chunk {chunk_count}: {len(chunk)} chars")

        llm_time_ms = int((time.time() - llm_start) * 1000)
        logger.debug(f"LLM streaming completed in {llm_time_ms}ms, {chunk_count} chunks")

        # Calculate total latency
        total_latency_ms = int((time.time() - start_time) * 1000)

        # Log performance breakdown
        logger.info(
            f"Streaming query {query.id} completed in {total_latency_ms}ms "
            f"(embed: {embedding_time_ms}ms, search: {search_time_ms}ms, "
            f"llm: {llm_time_ms}ms, chunks: {chunk_count})"
        )

        # Stage 5: Log query to repository (after streaming completes)
        try:
            # Estimate token count from response length (rough approximation)
            len(full_response.split())

            await self.query_repo.save_query(
                query_id=str(query.id),
                query_text=query.text,
                answer_text=full_response,
                latency_ms=total_latency_ms,
                token_usage=None,  # Would need full token count from LLM
            )
        except Exception as e:
            logger.error(f"Failed to log streaming query: {e}")
            # Don't fail the stream if logging fails

    def _filter_by_threshold(
        self,
        search_results: list[SearchResult],
    ) -> list[SearchResult]:
        """Filter search results by similarity threshold.

        Args:
            search_results: Raw results from vector search

        Returns:
            At most top_k results with similarity >= threshold, best first
        """
        filtered = [
            result
            for result in search_results
            if result.similarity_score >= self.similarity_threshold
        ]

        return filtered[: self.top_k]
