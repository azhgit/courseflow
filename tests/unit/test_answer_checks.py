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
        "根據提供的文件，沒有關於台北天氣的資訊。",
        "提供的文件中並未提及誰發明了電話。",
        "文件中找不到黑洞形成的相關資訊。",
        "無法從提供的資料中得知答案。",
        "很抱歉，我無法回答這個問題。",
        "根据提供的文档，没有提到谁发明了电话。",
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
        "原核細胞沒有細胞核。",
        "植物無法從土壤直接取得葡萄糖，所以需要進行光合作用。",
        "如果資料庫沒有提供索引，查詢會變慢。",
        "根據文件，條約沒有解決歐洲的緊張局勢。",
        "404 表示伺服器找不到這個網頁。",
        "Photosynthesis makes glucose. " * 12 + "The documents do not mention fungi.",
    ],
)
def test_real_answers_keep_their_sources(answer):
    assert not answer_indicates_no_information(answer)
