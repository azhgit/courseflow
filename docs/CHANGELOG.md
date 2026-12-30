# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Security

- `POST /api/v1/ingest`, `/api/v1/eval/run` and `/api/v1/eval/run/local` now require the `X-Admin-Key` header. They stay disabled until `ADMIN_API_KEY` is set.
- Rate limiting no longer trusts forged `X-Forwarded-For` or `X-Real-IP` headers. Deployments behind a proxy must set `TRUSTED_PROXY_COUNT`.

### Added

- Follow-up questions are rewritten into standalone questions before the search. "Where does it happen?" now finds the right document. Each follow-up uses one more Gemini request.
- The prompt names the language to answer in, taken from the script of the question (`domain/question_language.py`). Asking Gemini to work out the language itself failed on 3 of 6 real questions, including both follow-ups; naming it gave 6 of 6. Chinese "not in the documents" answers no longer list sources.

- The Wikipedia article "Russo-Ukrainian war" (revision of March 2026) is part of the repository and the search index. The live site already cited it, but its source preview failed because the file was missing.

### Fixed

- A question without matching documents no longer uses the daily budget. The budget was counted before the search, so 20 unrelated questions could block the site although Gemini was never asked for an answer.
- The message for a question without matching documents uses the language of the question (Chinese, Japanese, Korean or English). It was always English. The English text no longer ends with loose words from the question, such as "about will rain".
- A new knowledge base in the image now reaches existing deployments. The start script used to copy it only to an empty volume. The old index is kept, and `scripts/restore_index.sh` brings it back.
- Scraping an article again removes the old chunks that a shorter version no longer needs.
- The Wikipedia scraper converts the rendered HTML to Markdown. It used to strip wikitext with regular expressions, which left broken captions and markup, lost formulas such as CO₂, and put the whole article on one line. The files in `docs/scraped/` are rebuilt from the same article revisions and name their source and licence. The search index in `data/chroma/` is rebuilt from them.
- The source preview shows a connection error when a source cannot be loaded. It used to show built-in sample text as if it were the real document.
- The source preview renders Markdown with the same safe component as answers. It used to insert the document as raw HTML, and showed `**` and the metadata block of scraped documents.
- A Gemini 429 shows a clear message. Users used to see the raw JSON from Gemini. A used-up daily quota now says when it resets, and embeddings and evaluations stop retrying it.
- The default daily budget is 20, the real free limit of `gemini-2.5-flash-lite`. It was 300, so users saw Gemini errors first. The budget now resets at midnight Pacific time, together with Gemini.
- The global daily budget is now enforced. It was never wired into the running app.
- The per-IP limit now works on a new database. The `rate_limits` table was never created.
- Streaming no longer blocks the event loop while waiting for Gemini.
- Outages return 503 or 500. They used to look like "the documents do not contain information".
- `/health` stays 200 when the per-minute Gemini limit is reached. Use the new `/api/v1/livez` for liveness probes.
- `TOP_K_RESULTS`, `SIMILARITY_THRESHOLD` below 0.5 and `DATABASE_URL` for conversations now take effect.
- Answers cite every document they were based on, most relevant first. A filename match used to hide the real source.
- Answers are rendered as Markdown. Bold text and lists used to show raw `**` and `*`.
- `GET /api/v1/subjects` no longer fails with a validation error.
- `GET /api/v1/source` and `scripts/ingest_docs.py` use only the course content folders under `docs/`.
- New Chat aborts a running answer. Rate-limit errors are no longer shown as "Connection lost".

### Changed

- CourseFlow deploys to Railway. nginx in the frontend container forwards `/api/`, so the backend needs no public address.
- CI runs the frontend lint, tests and build.

### Removed

- `QuotaMiddleware`, which was never active and duplicated the per-IP limit.
- Zeabur configuration.
- `data/courseflow.db` is no longer tracked by git. The app creates an empty database on first start.

## [1.0.0] - 2026-02-25

### Added

#### 001-rag-qa
- Core RAG (Retrieval-Augmented Generation) system foundation
- Vector similarity retrieval using ChromaDB
- AI-powered answer generation with Google Gemini API
- Source citation and document attribution
- <2s P95 query latency optimization

#### 002-doc-ingestion
- Document loading and ingestion pipeline
- Batch embedding generation
- Automatic vector database synchronization
- Support for multiple document formats (Markdown, PDF)

#### 003-conversation-context
- Multi-turn conversation support
- Conversation history persistence
- Context-aware query understanding
- Session management

#### 004-streaming-responses
- Server-Sent Events (SSE) streaming endpoint: `POST /api/v1/query/stream`
- Incremental answer delivery with real-time chunks
- Structured SSE event types: `chunk`, `sources`, `done`, `error`
- Streaming error handlers for edge cases
- Conversation persistence with chunk reconstruction
- `/api/v1/metrics` endpoint for streaming metrics

#### 005-production-polish
- Rate limiting (configurable per user/IP)
- Token usage tracking and monitoring
- Structured logging across all services
- Health check endpoints and readiness probes
- Error handling and graceful degradation

#### 006-demo-protection
- Authentication and authorization layer
- API key management
- Role-based access control (RBAC)
- Request validation and sanitization

#### 007-react-frontend-mvp
- Interactive web frontend built with React
- Real-time query interface
- Conversation history UI
- Document source visualization

#### 008-zeabur-deployment
- Container configuration (Dockerfile)
- Zeabur deployment setup
- Environment variable management
- CI/CD pipeline automation

#### 009-wikipedia-scraper
- Automated Wikipedia web scraper
- MediaWiki API integration
- Rate limiting and retry mechanisms
- HTML cleaning and text normalization
- Batch document processing
- ChromaDB vector storage integration
- CLI tool for scraping management

### Fixed

- Improved error handling across all services
- Fixed edge cases in streaming response handling
- Optimized embedding generation performance
- Fixed ChromaDB connection reliability issues

### Changed

- Upgraded dependencies to latest stable versions
- Enhanced logging verbosity and clarity
- Improved API response consistency
- Refactored storage layer for better maintainability

### Security

- Added input validation for all API endpoints
- Implemented rate limiting to prevent abuse
- Secure API key management in environment variables

---

For detailed information on each feature, see the [docs/features/](docs/features/) directory.

