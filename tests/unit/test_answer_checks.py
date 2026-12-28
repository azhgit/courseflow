"""Tests for detecting "the documents do not answer this" replies."""

import pytest

from courseflow.application.answer_checks import answer_indicates_no_information


@pytest.mark.parametrize(
    "answer",
    [
        "I cannot answer that question. The provided documents do not contain information.",
        "This question cannot be answered from the context.",
        "The provided context doesn\u2019t mention the capital of France.",
        "Information about black holes was not found in the provided documents.",
        "The answer is not available in the context documents.",
        "There is no information about this topic.",
    ],
)
def test_refusals_are_detected(answer):
    assert answer_indicates_no_information(answer)


@pytest.mark.parametrize(
    "answer",
    [
        "A 404 status means the requested page was not found on the server.",
        "Prokaryotic cells do not contain a nucleus.",
        "Oxygen was not available in the early atmosphere.",
        "Photosynthesis converts light energy into chemical energy.",
        "Photosynthesis makes glucose. " * 12 + "The documents do not mention fungi.",
    ],
)
def test_real_answers_keep_their_sources(answer):
    assert not answer_indicates_no_information(answer)
