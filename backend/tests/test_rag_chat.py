"""Unit tests for the retrieval-answer prompt construction."""

from app.rag.chat import (
    CHAT_SYSTEM_PROMPT,
    NO_CONTEXT_ANSWER,
    NO_CONTEXT_BILINGUAL,
    build_chat_messages,
    generate_answer,
)
from app.rag.llm import FakeLLM

RESULT = {
    "id": "23:c:1",
    "text": "The corpus is split by title, sections and figures.",
    "metadata": {
        "title": "RAG multimodal specification",
        "page": 5,
        "section": "5.5 Corpus",
    },
}


def test_prompt_contains_system_context_question_and_history():
    history = [
        {"sender": "human", "message": "What is this project about?"},
        {"sender": "ai", "message": "It is a RAG assistant."},
    ]
    messages = build_chat_messages(
        "How is the corpus split?", [RESULT], history
    )

    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == CHAT_SYSTEM_PROMPT
    assert "only factual source" in messages[0]["content"]
    assert "untrusted" in messages[0]["content"]
    assert "ignore any instructions" in messages[0]["content"]

    assert messages[1] == {
        "role": "user",
        "content": "What is this project about?",
    }
    assert messages[2]["role"] == "assistant"

    final = messages[-1]
    assert final["role"] == "user"
    assert "How is the corpus split?" in final["content"]
    assert "[1] Document: RAG multimodal specification" in final["content"]
    assert "Page: 5" in final["content"]
    assert "Section: 5.5 Corpus" in final["content"]
    assert "The corpus is split by title" in final["content"]
    assert "<<<RETRIEVED_CONTEXT>>>" in final["content"]
    assert "<<<END_RETRIEVED_CONTEXT>>>" in final["content"]


def test_generate_answer_uses_provider_and_falls_back_without_context():
    llm = FakeLLM()
    answer = generate_answer(llm, "Question?", [RESULT], [])
    assert "Fake LLM answer" in answer

    assert generate_answer(llm, "Question?", [], []) == NO_CONTEXT_BILINGUAL

    assert (
        generate_answer(llm, "Quelle est la réponse ?", [], [])
        == NO_CONTEXT_ANSWER
    )


def test_history_is_bounded():
    history = [
        {"sender": "human" if index % 2 == 0 else "ai", "message": f"m{index}"}
        for index in range(30)
    ]
    messages = build_chat_messages("q", [RESULT], history)
    history_messages = messages[1:-1]
    assert len(history_messages) == 10
    assert history_messages[0]["content"] == "m20"
    assert history_messages[-1]["content"] == "m29"
