"""Convert the HTML of a Wikipedia article to Markdown.

The rendered HTML is used instead of wikitext, because wikitext templates carry content:
``{{chem2|CO2}}`` is only readable after Wikipedia has expanded it.
"""

import re
from collections.abc import Iterator

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import PreformattedString

# Page furniture, citations and media. Tables are dropped because their cells mean nothing
# as running text.
_DROP = ", ".join(
    [
        "head, style, script, link, meta, table, figure, img, audio, video, gallery, ul.gallery",
        "sup.reference, sup.mw-ref, sup.Inline-Template, .mw-references-wrap, .reflist, .refbegin",
        ".hatnote, .navbox, .infobox, .sidebar, .metadata, .noprint, .shortdescription",
        ".thumb, .ext-phonos, .mw-editsection, .portalbox, .sistersitebox, .side-box, .toc",
    ]
)
_DROP_SECTIONS = {
    "bibliography",
    "citations",
    "explanatory notes",
    "external links",
    "footnotes",
    "further reading",
    "general sources",
    "notes",
    "notes and references",
    "references",
    "see also",
    "sources",
    "works cited",
}
_HEADINGS = ["h2", "h3", "h4", "h5", "h6"]
_BLOCKS = [*_HEADINGS, "p", "ul", "ol", "dl", "blockquote", "pre", "div", "section"]
_SUBSCRIPT = str.maketrans("0123456789+-−()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₍₎")
_SUPERSCRIPT = str.maketrans("0123456789+-−()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁽⁾")


def html_to_markdown(html: str) -> str:
    """Return the article text as Markdown, without the title."""
    soup = BeautifulSoup(html, "html.parser")
    for math in soup.find_all("math"):
        # The formula sits in a hidden element next to an image, so move the TeX out first.
        tex = str(math.get("alttext", ""))
        if tex.startswith("{\\displaystyle "):
            tex = tex.removeprefix("{\\displaystyle ").removesuffix("}")
        (math.find_parent(class_="mwe-math-element") or math).replace_with(tex)
    for element in soup.select(_DROP):
        element.decompose()
    for element in soup.select("[style*=display]"):
        if not element.decomposed and _display(element) == "none":
            element.decompose()
    for stack in soup.select(".sfrac"):
        # Equations put a label below each term: "CO₂" above "carbon dioxide".
        rows = [span for span in stack.find_all("span") if _display(span) == "block"]
        if len(rows) == 2:
            stack.replace_with(f"{_inline(rows[0])} ({_inline(rows[1])})")
    for heading in soup.find_all(_HEADINGS):
        if heading.decomposed or _inline(heading).lower() not in _DROP_SECTIONS:
            continue
        section = heading.find_parent("section")
        (section or heading).decompose()

    blocks = list(_blocks(soup.body or soup))
    return "\n\n".join(_without_empty_sections(blocks))


def _display(element: Tag) -> str | None:
    """Return the CSS display value from the style attribute. The last one wins."""
    values = re.findall(r"display\s*:\s*([\w-]+)", str(element.get("style", "")))
    return values[-1] if values else None


def _blocks(parent: Tag) -> Iterator[str]:
    """Yield one Markdown block for each heading, paragraph, list or quote."""
    loose: list[str] = []  # inline text that is not inside a paragraph

    def flush() -> Iterator[str]:
        text = _tidy("".join(loose))
        loose.clear()
        if text:
            yield text

    for child in parent.children:
        if not isinstance(child, Tag) or not (child.name in _BLOCKS or child.find(_BLOCKS)):
            loose.append(_raw_text(child))
            continue
        yield from flush()
        if child.name in _HEADINGS:
            if text := _inline(child):
                yield f"{'#' * int(child.name[1])} {text}"
        elif child.name == "p":
            if text := _inline(child):
                yield text
        elif child.name in ("ul", "ol"):
            if items := _list_items(child):
                yield "\n".join(items)
        elif child.name == "dl":
            for item in child.find_all(["dt", "dd"], recursive=False):
                yield from _blocks(item)
        elif child.name == "blockquote":
            if quoted := "\n\n".join(_blocks(child)):
                yield "\n".join(f"> {line}".rstrip() for line in quoted.split("\n"))
        elif child.name == "pre":
            yield f"```\n{child.get_text().strip()}\n```"
        else:
            yield from _blocks(child)
    yield from flush()


def _list_items(parent: Tag, indent: str = "") -> list[str]:
    lines: list[str] = []
    for number, item in enumerate(parent.find_all("li", recursive=False), 1):
        nested = [n.extract() for n in item.find_all(["ul", "ol"]) if n.find_parent("li") is item]
        marker = f"{number}." if parent.name == "ol" else "-"
        text = _inline(item)
        if text:
            lines.append(f"{indent}{marker} {text}")
        for child in nested:
            lines += _list_items(child, indent + " " * (len(marker) + 1) if text else indent)
    return lines


def _inline(element: Tag) -> str:
    return _tidy(_raw_text(element))


def _raw_text(node: object) -> str:
    if isinstance(node, NavigableString):
        return "" if isinstance(node, PreformattedString) else str(node)
    if not isinstance(node, Tag):
        return ""
    if node.name == "br":
        return " "
    text = "".join(_raw_text(child) for child in node.children)
    if node.name in ("sub", "sup"):
        # CO₂ and 10⁶ read correctly without markup. Other text, such as "th", stays as it is.
        table = _SUBSCRIPT if node.name == "sub" else _SUPERSCRIPT
        text = text.strip()
        return text.translate(table) if all(ord(char) in table for char in text) else text
    return text


def _tidy(text: str) -> str:
    """Collapse whitespace and repair the gaps that removed elements leave."""
    text = re.sub(r"[\u200b\u2060\ufeff]", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\(\s*(?:[;,]\s*)+", "(", text)
    text = re.sub(r"\s*\(\s*\)", "", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+([,.;)])", r"\1", text)
    return text.strip()


def _without_empty_sections(blocks: list[str]) -> list[str]:
    """Drop headings that have no text below them, such as a section with only a table."""
    kept: list[str] = []
    lowest = 0  # level of the heading that follows; 0 at the end of the article
    has_text = False
    for block in reversed(blocks):
        match = re.match(r"(#{2,6}) ", block)
        if not match:
            has_text = True
        elif has_text or lowest > len(match[1]):
            lowest = len(match[1])
            has_text = False
        else:
            continue
        kept.append(block)
    return kept[::-1]
