"""The reply when the search finds no document for a question."""

from courseflow.domain.question_language import question_language

_TRADITIONAL = "我無法回答這個問題。提供的文件中沒有相關資訊。"
_MESSAGES = {
    "Traditional Chinese": _TRADITIONAL,
    "Simplified Chinese": "我无法回答这个问题。提供的文档中没有相关信息。",
    # The characters fit both scripts.
    "Chinese": _TRADITIONAL,
    "Japanese": "この質問には回答できません。提供された文書に関連する情報がありません。",
    "Korean": "이 질문에 답변할 수 없습니다. 제공된 문서에 관련 정보가 없습니다.",
}


def no_answer_message(question: str, topic: str) -> str:
    """Say in the language of the question that no document matches.

    Gemini is not called here, so the text is fixed. The topic is only used in English: it is
    found by splitting on spaces, which does not work for Chinese or Japanese.
    """
    return _MESSAGES.get(question_language(question) or "") or (
        "I cannot answer that question. "
        f"The provided documents do not contain information about {topic}."
    )
