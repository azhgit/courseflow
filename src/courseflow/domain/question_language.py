"""Name the language of a question from its script."""

import re

_KANA = re.compile(r"[\u3041-\u30ff]")
_HANGUL = re.compile(r"[\uac00-\ud7a3]")
_HAN = re.compile(r"[\u4e00-\u9fff]")


def _fits(text: str, encoding: str) -> bool:
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        return False
    return True


def question_language(question: str) -> str | None:
    """Return the language to answer in, or None when the script does not decide it.

    Latin script is None: English and Spanish use the same letters.
    """
    if _KANA.search(question):
        return "Japanese"
    if _HANGUL.search(question):
        return "Korean"
    han = "".join(_HAN.findall(question))
    if not han:
        return None
    # Big5 has only Traditional characters and GB2312 only Simplified ones. Many characters
    # are in both, so a short question can fit both. Big5 also has 么, but Traditional text
    # writes 麼.
    traditional = _fits(han, "big5") and "么" not in han
    simplified = _fits(han, "gb2312")
    if traditional and not simplified:
        return "Traditional Chinese"
    if simplified and not traditional:
        return "Simplified Chinese"
    return "Chinese"
