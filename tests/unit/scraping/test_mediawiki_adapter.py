"""Unit tests for the MediaWiki adapter."""

import httpx
import pytest

from courseflow.domain.scraping.exceptions import ArticleNotFoundError
from courseflow.infrastructure.scrapers.mediawiki import MediaWikiAdapter

PAGES = "/w/rest.php/v1/page"


def _adapter(handler) -> MediaWikiAdapter:
    adapter = MediaWikiAdapter(rate_limit=10)
    adapter.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=True
    )
    return adapter


async def test_fetch_article_follows_redirects_to_the_rendered_html() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"{PAGES}/Carbon_Fixation/with_html":
            target = f"{PAGES}/Biological_carbon_fixation/with_html"
            return httpx.Response(307, headers={"location": target})
        assert request.url.path == f"{PAGES}/Biological_carbon_fixation/with_html"
        page = {"id": 1, "title": "Biological carbon fixation", "html": "<p>Text</p>"}
        return httpx.Response(200, json=page)

    article = await _adapter(handler).fetch_article("Carbon Fixation")

    assert article["title"] == "Carbon Fixation"
    assert article["canonical_title"] == "Biological carbon fixation"
    assert article["source_url"].endswith("/wiki/Biological_carbon_fixation")
    assert article["raw_api_response"]["html"] == "<p>Text</p>"


async def test_missing_article() -> None:
    with pytest.raises(ArticleNotFoundError):
        await _adapter(lambda _: httpx.Response(404)).fetch_article("Nothing")
