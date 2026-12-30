"""Wikipedia HTML becomes clean Markdown."""

import pytest

from courseflow.infrastructure.scrapers.wikipedia_html import html_to_markdown


def test_article_structure():
    html = """
    <section><p>The <b>first</b> <a href="./X">link</a>.</p></section>
    <section><h2>History</h2><p>Text.</p>
      <ul><li>One<ul><li>Nested</li></ul></li><li>Two</li></ul>
      <ol><li>First</li><li>Second</li></ol>
      <section><h3>Details</h3><blockquote><p>Quote.</p></blockquote></section>
    </section>"""

    assert html_to_markdown(html) == (
        "The first link.\n\n## History\n\nText.\n\n- One\n  - Nested\n- Two\n\n"
        "1. First\n2. Second\n\n### Details\n\n> Quote."
    )


def test_media_citations_and_page_furniture_are_removed():
    html = """
    <figure><img src="x.jpg"><figcaption>The <a>sugars</a> produced are stored.</figcaption></figure>
    <table class="infobox"><tr><td>Date</td></tr></table>
    <div class="hatnote">See also: X</div>
    <p>A fact<sup class="mw-ref reference">[1]</sup>.<style>.a{}</style><!-- hidden --></p>"""

    assert html_to_markdown(html) == "A fact."


@pytest.mark.parametrize("title", ["References", "See also", "External links"])
def test_reference_sections_are_removed(title):
    html = f"""<section><h2>Body</h2><p>Text.</p></section>
    <section><h2>{title}</h2><ul><li>Item</li></ul><section><h3>Sub</h3><p>x</p></section></section>"""

    assert html_to_markdown(html) == "## Body\n\nText."


def test_headings_without_text_are_removed():
    html = "<h2>A</h2><h3>Only a table</h3><table></table><h2>B</h2><h3>C</h3><p>Text.</p>"

    assert html_to_markdown(html) == "## B\n\n### C\n\nText."


def test_formulas_stay_readable():
    html = """<p>CO<sub>2</sub>, 10<sup>-6</sup>, 19<sup>th</sup>, Fd<sub>(red)</sub></p>
    <p><span class="mwe-math-element"><span style="display: none;">
      <math alttext="{\\displaystyle E=mc^{2}}"></math></span><img src="x"></span></p>"""

    assert html_to_markdown(html) == "CO₂, 10⁻⁶, 19th, Fd(red)\n\nE=mc^{2}"


def test_labelled_equation_terms():
    """The style says none, then inline-block. Browsers use the last value."""

    def term(top, label):
        return (
            '<span class="sfrac"><span style="display:none;display:inline-block">'
            f'<span style="display:block">{top}</span>'
            f'<span style="display:block"><span>{label}</span></span></span></span>'
        )

    html = (
        f"<dl><dd>{term('CO<sub>2</sub>', 'carbon<br/>dioxide')} → {term('O', 'oxygen')}</dd></dl>"
    )

    assert html_to_markdown(html) == "CO₂ (carbon dioxide) → O (oxygen)"


def test_hidden_text_is_removed():
    assert html_to_markdown('<p>Seen<span style="display:none">Hidden</span></p>') == "Seen"


def test_gaps_from_removed_elements_are_repaired():
    html = '<p>Brexit (<span class="ext-phonos">x</span>; a word) and X (<span class="noprint">y</span>) end .</p>'

    assert html_to_markdown(html) == "Brexit (a word) and X end."
