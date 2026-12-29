"""Checks on generated answers."""

import re

# Refusals come first in an answer, so later sentences are not inspected. The patterns tie
# the negation to the source material: "a 404 means the page was not found" is a real answer.
# Answers follow the language of the question. English and Chinese refusals are recognised; in
# other languages a refusal keeps its sources.
_OPENING_CHARS = 300
_MATERIAL = r"(?:context|documents?|texts?|sources?|materials?|excerpts?)"
_ZH_MATERIAL = (
    r"(?:文件|文檔|文档|文本|上下文|來源|来源|材料|(?:資料|资料)(?![庫库])|提供的[內内]容)"
)
_ZH_INFO = r"(?:資訊|資料|信息|资料|答案|內容|内容)"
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
    | (?:無法|无法|不能)回答
    | (?:無法|无法)[從从][^。]{{0,20}}{_ZH_MATERIAL}
    | {_ZH_MATERIAL}[^。]{{0,30}}(?:沒有|没有|未)[^。]{{0,6}}(?:提到|提及|提供|包含|說明|说明|記載|记载)
    | {_ZH_MATERIAL}[^。]{{0,30}}(?:沒有|没有|找不到)[^。]{{0,30}}{_ZH_INFO}
    | (?:沒有|没有|找不到)(?:任何)?(?:關於|关于|有關|有关|相關|相关)[^。]{{0,30}}{_ZH_INFO}
    """,
    re.VERBOSE | re.DOTALL,
)


def answer_indicates_no_information(answer: str) -> bool:
    """Return True if the LLM said the documents do not answer the question.

    Callers use this to drop sources, because citing documents for a refusal is misleading.
    """
    opening = answer[:_OPENING_CHARS].lower().replace("\u2019", "'")
    return _REFUSAL.search(opening) is not None
