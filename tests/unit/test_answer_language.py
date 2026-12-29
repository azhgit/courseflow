"""The prompt tells Gemini to answer in the language of the question."""

from courseflow.infrastructure.llm.gemini import GeminiLLMClient


def test_language_rule_follows_the_documents_and_the_question():
    """English documents pull the answer towards English, so the rule must come after them."""
    question = "光合作用是什麼？"
    prompt = GeminiLLMClient(api_key="test-key")._build_prompt(question, ["An English document."])

    rule = prompt.index("language and script of the student question")
    assert prompt.index("An English document.") < prompt.index(question) < rule
