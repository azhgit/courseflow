# 009 - Wikipedia Knowledge Base Scraper

## Summary
This feature adds a CLI-driven Wikipedia ingestion pipeline that fetches article content, processes it into chunks, and stores it in ChromaDB for RAG retrieval.

## Key Capabilities
- Topic-based scraping via CLI.
- MediaWiki API integration (official source).
- Configurable rate limiting (`--rate-limit`) with safe default.
- Retry with exponential backoff for transient failures.
- Content processing and chunking with metadata.
- Automatic ChromaDB ingestion and deduplication by canonical URL.
- Dry-run mode for planning without DB writes.

## Primary CLI Flow
```bash
python -m courseflow.cli.scraper --topics "French_Revolution" "World_War_I"
```

Useful options:
- `--dry-run`
- `--rate-limit <float>`
- topic list for batch operations

## Content Cleaning
The scraper reads the rendered HTML (`/page/{title}/with_html`) and converts it to Markdown in `infrastructure/scrapers/wikipedia_html.py`.

- **Why not wikitext:** templates carry content. `{{chem2|CO2}}` is only readable after Wikipedia expands it, and nested markup cannot be removed safely with regular expressions.
- **Kept:** headings, paragraphs, lists, quotes and formulas (`CO₂`, `H⁺`).
- **Removed:** images and captions, tables, infoboxes, citations, and sections such as "References" and "See also".
- **Revisions:** the files in `docs/scraped/` were rebuilt on 2026-12-30 from the revisions that were live at each file's `scraped_at`. One block of broken markup in the Brexit revision was removed by hand.
- **Search index:** changing these files does not update ChromaDB. Scrape without `--no-ingest` to index the new text.

### Search comparison (2026-12-30)
The nine public articles were re-indexed in a copy of the live index, which is now `data/chroma/`, and compared with 44 fixed questions (15 golden, 29 about the articles).

| | Old index | New index |
|---|---|---|
| Right document first | 44/44 | 44/44 |
| Answer in the top 3 chunks (article questions) | 29/29 | 29/29 |
| Answer in the first chunk (article questions) | 27/29 | 27/29 |
| Scraped chunks with leftover markup | 124/125 | 0/121 |

Retrieval did not change; the text sent to Gemini is clean. The questions were easy enough for both indexes to score full marks, and generated answers were not compared.

### Tenth article (2026-12-30)
`Russo-Ukrainian_War.md` was in the live index but not in the repository, so the site cited it and the source preview failed. It is now in `docs/scraped/` with its 15 chunks in `data/chroma/` (147 → 162 chunks). The results of the 44 questions above are identical before and after.

The war is ongoing and the text is the revision of March 2026. Scrape the article again to update it.

## Test Guide
### Automated
```bash
pytest tests/unit/scraping -v
pytest tests/integration/scrapers -v
```

### Manual Smoke Test
1) Run dry-run on a known topic.
2) Run real scrape for 1-2 topics.
3) Verify output documents and Chroma ingestion.
4) Query API for one scraped topic and confirm retrieval.

### Failure Cases
- Non-existent topic should be reported without crashing entire run.
- Temporary HTTP/DB failures should retry and log attempts.

## Success Signals
- Scraped topics become searchable in RAG results.
- CLI reports clear success/failure statistics.
- Re-scraping updates existing entries instead of duplicating.
