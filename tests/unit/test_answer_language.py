"""The prompt tells Gemini which language to answer in."""

import pytest

from courseflow.domain.question_language import question_language
from courseflow.infrastructure.llm.gemini import GeminiLLMClient


@pytest.mark.parametrize(
    ("question", "language"),
    [
        ("它在哪裡發生？", "Traditional Chinese"),
        ("Python 的 async/await 怎麼運作？", "Traditional Chinese"),
        ("什么是有丝分裂？", "Simplified Chinese"),
        ("光合作用是什麼？", "Traditional Chinese"),
        ("原因是什么", "Simplified Chinese"),
        ("何故", "Chinese"),
        ("光合成とは何ですか？", "Japanese"),
        ("광합성이란 무엇인가요?", "Korean"),
        ("When did it end?", None),
        ("¿Qué es la fotosíntesis?", None),
    ],
)
def test_question_language(question, language):
    assert question_language(question) == language


@pytest.mark.parametrize(
    ("question", "rule"),
    [
        ("它在哪裡發生？", "whole answer in Traditional Chinese"),
        ("When did it end?", 'the language of this question: "When did it end?"'),
    ],
)
def test_language_rule_follows_the_documents_and_the_question(question, rule):
    """English documents pull the answer towards English, so the rule must come after them."""
    prompt = GeminiLLMClient(api_key="test-key")._build_prompt(question, ["An English document."])

    assert prompt.index("An English document.") < prompt.index(question) < prompt.index(rule)
