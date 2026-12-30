#!/usr/bin/env bash
# Swap the knowledge base with the one that the last update replaced.
# Run it in the container, then restart the service. Run it again to undo.
set -euo pipefail

seed=seed/chroma
live=data/chroma
previous=data/chroma.previous

if [[ ! -f $previous/chroma.sqlite3 ]]; then
  echo "no previous knowledge base in $previous" >&2
  exit 1
fi

# Mark the restored index with the current seed, or the next start would replace it again.
sha256sum "$seed/chroma.sqlite3" | cut -d' ' -f1 >"$previous/SEED_VERSION"
rm -rf "$live.swap"
mv "$live" "$live.swap"
mv "$previous" "$live"
mv "$live.swap" "$previous"
echo "restored; restart the service to load it"
