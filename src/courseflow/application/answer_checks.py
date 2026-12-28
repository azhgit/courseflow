"""Checks on generated answers."""

import re

# Refusals come first in an answer, so later sentences are not inspected. The patterns tie
# the negation to the source material: "a 404 means the page was not found" is a real answer.
_OPENING_CHARS = 300
_MATERIAL = r"(?:context|documents?|texts?|sources?|materials?|excerpts?)"
_REFUSAL = re.compile(
    rf"""
    \bcannot\ (?:answer|be\ answered)\b
    | \bi\ cannot\ provide\b
    | \bunable\ to\ answer\b
    | \banswer\ cannot\ be\ found\b
    | \binsufficient\ information\b
    | \bno\ information\b
    | \b{_MATERIAL}\b.{{0,60}}\b(?:do|does)(?:\ not|n't)\ (?:contain|mention|provide|include)\b
    | \bnot\ (?:found|available|mentioned|provided|included|contained)\b.{{0,40}}\b{_MATERIAL}\b
    """,
    re.VERBOSE | re.DOTALL,
)


def answer_indicates_no_information(answer: str) -> bool:
    """Return True if the LLM said the documents do not answer the question.

    Callers use this to drop sources, because citing documents for a refusal is misleading.
    """
    opening = answer[:_OPENING_CHARS].lower().replace("\u2019", "'")
    return _REFUSAL.search(opening) is not None
