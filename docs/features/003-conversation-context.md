# 003 - Multi-turn Conversation Context

## Summary
This feature adds conversation continuity so users can ask follow-up questions without repeating prior context.

## Key Capabilities
- Optional `conversation_id` on query requests.
- Auto-create conversation when `conversation_id` is omitted or null.
- Persist user/assistant turns in SQLite.
- Include recent history in prompt context.
- Token-budget-based history trimming (older turns removed first).
- UUID4 conversation identifiers.

## Primary API
- `POST /api/v1/query` (with optional `conversation_id`)

## How It Works
1. Resolve conversation (create new or load existing).
2. Fetch recent turns for context.
3. Apply token budget / turn limit.
4. If there is history, rewrite the question into a standalone search question.
5. Execute normal RAG retrieval with the rewritten question. Generate the answer from the original question and the history.
6. Persist completed turn and return `conversation_id`.

## Follow-up Question Rewriting

The search only sees one sentence. "Where does it happen?" does not say what "it" is, so the search used to return unrelated documents. One short Gemini call now turns it into "Where does photosynthesis happen?".

| Decision | Reason |
|---|---|
| The rewrite is used only for the search | A bad rewrite cannot change what the user asked |
| The first question is never rewritten | It has no history, so the call would be wasted |
| On an error, a 5 s timeout or an unusable reply, search with the original question | The rewrite is an improvement, not a requirement |
| The rewrite counts against the daily budget and the per-minute limit | It is a real Gemini request |
| When a limit is reached, skip the rewrite and still answer. The rewrite never takes the last unit of the daily budget | The answer matters more |

Measured on 2026-12-29 with `gemini-2.5-flash-lite` and the project's knowledge base. The 10 cases were written by hand: 9 follow-ups and 1 change of topic.

| | Original question | Rewritten question |
|---|---|---|
| Correct document ranked first | 3 of 10 | 10 of 10 |

The rewrite took 0.3 to 0.5 s in 9 cases and 1.1 s in 1 case. The answer starts that much later.

## Test Guide
### Automated
```bash
pytest tests/unit -v
pytest tests/integration -v
```

### Manual Smoke Test
1) First query (no conversation id):
```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{"query":"How do async functions work in Python?"}'
```
2) Follow-up query (reuse returned `conversation_id`):
```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{"query":"What about error handling?","conversation_id":"<UUID>"}'
```
Expected: second answer reflects prior context.

## Success Signals
- Follow-up quality improves with context.
- New conversation is created automatically when needed.
- Invalid `conversation_id` returns a clear 404-style error.
