"""The fixed reply for a question without matching documents."""

import pytest

from courseflow.application.answer_checks import answer_indicates_no_information
from courseflow.application.no_answer import no_answer_message


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("台北明天會下雨嗎？", "我無法回答這個問題。"),
        ("明天会下雨吗？", "我无法回答这个问题。"),
        ("何故", "我無法回答這個問題。"),
        ("明日は雨ですか？", "この質問には回答できません。"),
        ("내일 비가 오나요?", "이 질문에 답변할 수 없습니다."),
        ("Will it rain tomorrow?", "I cannot answer that question."),
    ],
)
def test_message_uses_the_language_of_the_question(question, start):
    assert no_answer_message(question, "rain tomorrow").startswith(start)


def test_english_message_names_the_topic():
    assert no_answer_message("Will it rain?", "rain").endswith("information about rain.")


@pytest.mark.parametrize("question", ["台北明天會下雨嗎？", "明天会下雨吗？", "Will it rain?"])
def test_message_counts_as_a_refusal(question):
    assert answer_indicates_no_information(no_answer_message(question, "rain"))
