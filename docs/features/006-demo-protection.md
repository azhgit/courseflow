# 006 - Demo Quota Protection Middleware

## Summary
This feature protects live demos from quota exhaustion by combining per-IP limits, daily budget control, and cache bypass for predefined demo questions.

## Key Capabilities
- Per-IP hourly limit (`RateLimitMiddleware`, fixed 60-minute window, stored in SQLite).
- Global daily request budget (`QuotaService.consume_daily_budget()`, called by the RAG service after the search, right before Gemini).
- A question without matching documents does not use the budget. When the budget is used up, requests stop before the search.
- Pre-cached demo questions that bypass quota usage.
- Quota status visibility endpoint.
- Warning state when daily usage is high.
- Fail-closed behavior when quota storage is unavailable.

## Scope
- The daily budget applies to `/api/v1/query` and `/api/v1/query/stream`.
- The per-IP limit applies to every endpoint except `/health`.
- Client IPs come from the connection, or from `X-Forwarded-For` when `TRUSTED_PROXY_COUNT` is set.

## Test Guide
### Automated
```bash
pytest tests -v
```

### Manual Smoke Test
1) Send repeated requests from same IP and verify hourly cap behavior.
2) Hit a cached demo question and verify no quota consumption.
3) Check quota status endpoint fields: used, remaining, warning, reset time.

### Error Cases
- Daily budget used up -> HTTP 429 `daily_quota_exceeded` (SSE `error` event on the stream endpoint).
- Quota storage unavailable -> HTTP 503.

## Success Signals
- Demo remains available under bursty traffic.
- Common demo prompts stay responsive via cache.
- Operators can monitor quota health in real time.
