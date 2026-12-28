# Railway Deployment

## Architecture

```
Browser ──HTTPS──> frontend (nginx, public) ──/api/, private network──> backend (FastAPI) ──> volume /app/data
                                                                              └──> Gemini API
```

- Only `frontend` has a public domain. `backend` is reachable only on Railway's private network.
- The browser sees one origin, so it makes no CORS requests.
- The volume holds SQLite and ChromaDB. On the first start, `scripts/start.sh` copies the
  knowledge base from the image into the empty volume. Later starts leave the volume alone.

## Services

| | backend | frontend |
|---|---|---|
| Source folder | repository root | `src/frontend` |
| Volume | `/app/data` | none |
| Public domain | none | yes, port 8080 |

### backend variables

| Variable | Value | Why |
|---|---|---|
| `GEMINI_API_KEY` | secret | |
| `ADMIN_API_KEY` | secret, `openssl rand -hex 32` | Protects ingest and evaluation |
| `PORT` | `8000` | The frontend uses this port |
| `TRUSTED_PROXY_COUNT` | `1` | nginx sends exactly one `X-Forwarded-For` value |
| `CORS_ORIGINS` | the frontend URL | |
| `QUOTA_HOURLY_LIMIT` / `QUOTA_DAILY_BUDGET` | `100` / `300` | Protects the free Gemini quota |
| `EVAL_SCHEDULE_ENABLED` | `false` | The daily evaluation uses the same Gemini quota |
| `LOCAL_UNLIMITED` / `MOCK_QUERY_MODE` | `false` | |

### frontend variables

| Variable | Value | Why |
|---|---|---|
| `PORT` | `8080` | |
| `BACKEND_URL` | `http://${{backend.RAILWAY_PRIVATE_DOMAIN}}:8000` | |
| `CLIENT_IP_SOURCE` | `$http_x_real_ip` | Railway's edge puts the real client IP in `X-Real-IP` |

`CLIENT_IP_SOURCE=$http_x_real_ip` is safe only behind an edge that overwrites `X-Real-IP`. Without
one, keep the default `$remote_addr`, or clients can forge their IP and bypass the rate limit.

## Deploy

Run from the repository root:

```bash
railway link --project courseflow --environment production
railway up --service backend --detach
railway up src/frontend --path-as-root --service frontend --detach
railway deployment list --service backend
```

`railway up` uploads the working tree, including uncommitted changes. `.railwayignore` keeps local
databases and internal reports out of the upload. `.gitignore` keeps `.env` out.

Set a secret without leaving it in the shell history:

```bash
openssl rand -hex 32 | tr -d '\n' | railway variable set ADMIN_API_KEY --stdin --service backend
```

## Verify

```bash
URL=https://<frontend-domain>
curl -s "$URL/api/v1/livez"
curl -s "$URL/api/v1/health"
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$URL/api/v1/ingest"     # 401
curl -sN -X POST "$URL/api/v1/query/stream" -H 'content-type: application/json' \
  -d '{"query":"What is photosynthesis?"}'
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| 502 on `/api/` for a few seconds | The backend is restarting. A service with a volume cannot run two instances at once, so each redeploy has a short gap |
| 502 on `/api/` that stays | `BACKEND_URL` or the backend `PORT` is wrong. Check `railway logs --service backend` |
| Every user hits the hourly limit together | `CLIENT_IP_SOURCE` or `TRUSTED_PROXY_COUNT` is wrong, so all requests share one IP |
| New documents in the image do not appear | The volume already has a knowledge base, so the seed is not copied. Use `POST /api/v1/ingest`, or empty `/app/data/chroma` and redeploy |
| Ingest returns 503 | `ADMIN_API_KEY` is empty |
