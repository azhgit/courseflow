#!/usr/bin/env bash
set -euo pipefail

# A mounted volume hides the data directory baked into the image, so the knowledge base
# ships in seed/ and is copied over on first start.
mkdir -p data
if [[ ! -f data/chroma/chroma.sqlite3 ]]; then
  echo "[start] empty data directory, copying seed knowledge base"
  rm -rf data/chroma.tmp
  cp -R seed/chroma data/chroma.tmp
  rm -rf data/chroma
  mv data/chroma.tmp data/chroma
fi

echo "[start] starting API on port ${PORT}"
# --host "": listen on IPv4 and IPv6, because private networks may use either.
# --no-proxy-headers: the app resolves client IPs itself (see TRUSTED_PROXY_COUNT).
exec uvicorn courseflow.api.main:app --host "" --port "${PORT}" --no-proxy-headers
