#!/usr/bin/env bash
set -euo pipefail

# A mounted volume hides the data directory baked into the image, so the knowledge base
# ships in seed/ and is copied over when the volume has none, or has one from another seed.
seed=seed/chroma
live=data/chroma
previous=data/chroma.previous # one backup, see scripts/restore_index.sh

mkdir -p data
if [[ -f $seed/chroma.sqlite3 ]]; then
  version=$(sha256sum "$seed/chroma.sqlite3" | cut -d' ' -f1)
  if [[ ! -f $live/chroma.sqlite3 || "$(cat "$live/SEED_VERSION" 2>/dev/null)" != "$version" ]]; then
    echo "[start] installing knowledge base ${version:0:12}"
    rm -rf "$live.tmp"
    cp -R "$seed" "$live.tmp"
    # The marker moves together with the index, so an interrupted start cannot separate them.
    echo "$version" >"$live.tmp/SEED_VERSION"
    if [[ -f $live/chroma.sqlite3 ]]; then
      echo "[start] keeping the old knowledge base in $previous"
      rm -rf "$previous"
      mv "$live" "$previous"
    fi
    rm -rf "$live"
    mv "$live.tmp" "$live"
  fi
fi

echo "[start] starting API on port ${PORT}"
# --host "": listen on IPv4 and IPv6, because private networks may use either.
# --no-proxy-headers: the app resolves client IPs itself (see TRUSTED_PROXY_COUNT).
exec uvicorn courseflow.api.main:app --host "" --port "${PORT}" --no-proxy-headers
