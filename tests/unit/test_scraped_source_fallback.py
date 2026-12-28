"""Chunks scraped before `source` was stored must still name their document."""

import pytest

from courseflow.infrastructure.vector_store.chroma import _document_source


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        ({"source": "docs/biology/mitosis.md"}, "docs/biology/mitosis.md"),
        ({"article_title": "Photosynthesis"}, "docs/scraped/Photosynthesis.md"),
        ({"article_title": "World War I"}, "docs/scraped/World_War_I.md"),
        ({}, ""),
    ],
)
def test_document_source(metadata, expected):
    assert _document_source(metadata) == expected
