"""Tests for the decision-aware chat graph and its typed parsers."""

import json

from app.rag.chat import NO_CONTEXT_ANSWER
from app.rag.chat_graph import (
    CHITCHAT_ANSWER,
    build_chat_graph,
    is_greeting,
    looks_like_metadata_query,
)
from app.rag.decision import GateDecision, JudgeDecision, gate_from_answers
from app.rag.llm import FakeLLM
from app.rag.rewrite import rewrite_from_payload, rewrite_query

CHUNK_1 = {
    "id": "1:c:0",
    "text": "Les réseaux de neurones convolutifs servent à la vision.",
    "metadata": {"document_id": 1, "title": "Réseaux de neurones", "page": 4},
    "distance": 0.1,
    "score": 0.9,
}
CHUNK_2 = {
    "id": "2:c:0",
    "text": "Un second passage sur les transformers.",
    "metadata": {"document_id": 2, "title": "Transformers", "page": 12},
    "distance": 0.2,
    "score": 0.8,
}


class FakeJudge:
    def __init__(self, needs_context=False, conversational=False):
        self.value = needs_context
        self.conversational = conversational
        self.calls = []

    def judge(self, message, history=None):
        self.calls.append((message, list(history or [])))
        return JudgeDecision(self.value, self.conversational)


class ExplodingJudge:
    def judge(self, *args, **kwargs):
        raise AssertionError("judge must not be called")


class FakeGrader:
    def __init__(self, decision=None):
        self.decision = decision or GateDecision((0,), True, 0)
        self.calls = []

    def grade(self, question, results):
        self.calls.append((question, results))
        return self.decision


class ExplodingGrader:
    def grade(self, *args, **kwargs):
        raise AssertionError("grader must not be called")


class FakeRetriever:
    def __init__(self, chunks=None, documents=None):
        self.chunks = chunks if chunks is not None else [CHUNK_1]
        self.documents = documents or []
        self.queries = []
        self.filters = []

    def query_chunks(self, query, n_results=5):
        self.queries.append(query)
        return {
            "ids": [[chunk["id"] for chunk in self.chunks]],
            "documents": [[chunk["text"] for chunk in self.chunks]],
            "metadatas": [[chunk["metadata"] for chunk in self.chunks]],
            "distances": [[chunk["distance"] for chunk in self.chunks]],
        }

    def search_documents(self, **filters):
        self.filters.append(filters)
        return self.documents


class JsonLLM:
    name = "json"

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def chat(self, messages):
        self.calls.append(messages)
        return self.reply


class ExplodingLLM:
    name = "explode"

    def chat(self, messages):
        raise AssertionError("this model must not run")


def _rewrite_reply(**overrides):
    payload = {
        "query": "réseaux de neurones 2023",
        "filiere": None,
        "year": 2023,
        "encadrant": None,
        "author": None,
    }
    payload.update(overrides)
    return json.dumps(payload)


# --------------------------------------------------------------------------- #
# Typed parsers and deterministic guards
# --------------------------------------------------------------------------- #


def test_gate_parser_keeps_relevant_passages_and_citation():
    answers = {
        "passage_1": {"type": "noul", "noul": 0.2},
        "passage_2": {"type": "noul", "noul": 0.8},
        "citation": {"type": "choice", "choice": "passage_2"},
    }
    decision = gate_from_answers(answers, 2, threshold=0.5)

    assert decision.relevant == (1,)
    assert decision.sufficient is True
    assert decision.citation == 1


def test_gate_parser_abstains_without_relevant_passages():
    answers = {"passage_1": {"type": "noul", "noul": 0.2}}
    decision = gate_from_answers(answers, 1, threshold=0.5)

    assert decision.relevant == ()
    assert decision.sufficient is False
    assert decision.citation is None


def test_gate_parser_cites_best_passage_when_choice_is_none():
    answers = {
        "passage_1": {"type": "noul", "noul": 0.6},
        "passage_2": {"type": "noul", "noul": 0.8},
        "citation": {"type": "choice", "choice": "none"},
    }
    decision = gate_from_answers(answers, 2, threshold=0.5)

    assert decision.sufficient is True
    assert decision.citation == 1


def test_gate_parser_answers_multi_part_question_with_partial_context():
    # Regression: "formula of SSIM and the display" scored passage_1=0.89 but
    # a global "answerable" question scored 0.30 and used to veto the answer.
    answers = {
        "answerable": {"type": "noul", "noul": 0.3},
        "passage_1": {"type": "noul", "noul": 0.89},
        "citation": {"type": "choice", "choice": "passage_1"},
    }
    decision = gate_from_answers(answers, 1, threshold=0.5)

    assert decision.sufficient is True
    assert decision.relevant == (0,)
    assert decision.citation == 0


def test_greeting_regex_is_narrow():
    assert is_greeting("bonjour")
    assert is_greeting("Merci beaucoup !")
    assert is_greeting("  hello  ")
    assert is_greeting("ok thankyou")
    assert is_greeting("ok, thank you")
    assert is_greeting("great, thanks")
    assert is_greeting("got it")
    # A greeting followed by a question is a question, not small talk.
    assert not is_greeting("bonjour, quelle est la formule de SSIM ?")
    assert not is_greeting("what is the formula of SSIM?")


def test_metadata_cue_detection():
    assert looks_like_metadata_query("Quels rapports de GEE en 2024 ?")
    assert looks_like_metadata_query("liste les documents")
    assert looks_like_metadata_query("qui est l'encadrant ?")
    assert not looks_like_metadata_query("what is the formula of SSIM?")


def test_rewrite_drops_invented_filters_and_falls_back():
    rewrite = rewrite_from_payload(
        {"query": "  rapport   GEE ", "filiere": "NOPE", "year": "abcd"},
        "raw message",
    )
    assert rewrite.query == "rapport GEE"
    assert rewrite.filiere is None
    assert rewrite.year is None

    fallback = rewrite_from_payload(None, "raw message")
    assert fallback.query == "raw message"


def test_rewrite_returns_raw_message_on_invalid_json():
    rewrite = rewrite_query(JsonLLM("not json at all"), "et pour 2023 ?", [])
    assert rewrite.query == "et pour 2023 ?"


# --------------------------------------------------------------------------- #
# Graph behaviour
# --------------------------------------------------------------------------- #


def test_greeting_skips_models_and_retrieval():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=ExplodingJudge(),
        grader=ExplodingGrader(),
        llm=ExplodingLLM(),
        rewrite_llm=ExplodingLLM(),
    )

    state = graph.invoke({"question": "bonjour", "history": [], "top_k": 6})

    assert state["answer"] == CHITCHAT_ANSWER
    assert state["relevant"] == []
    assert retriever.queries == []

    english = graph.invoke({"question": "hello", "history": [], "top_k": 6})
    assert english["answer"].startswith("Hello!")


def test_technical_question_with_greeting_is_not_small_talk():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=FakeGrader(),
        llm=FakeLLM(),
        rewrite_llm=ExplodingLLM(),
    )

    state = graph.invoke(
        {"question": "bonjour, quelle est la formule de SSIM ?", "history": [], "top_k": 6}
    )

    assert retriever.queries == ["bonjour, quelle est la formule de SSIM ?"]
    assert "Fake LLM answer" in state["answer"]


def test_conversational_judge_uses_smalltalk_model():
    retriever = FakeRetriever()
    smalltalk = JsonLLM("You're welcome! Ask me anything about the reports.")
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(conversational=True),
        grader=ExplodingGrader(),
        llm=ExplodingLLM(),
        rewrite_llm=None,
        smalltalk_llm=smalltalk,
    )

    state = graph.invoke(
        {
            "question": "that's great, thank you so much",
            "history": [],
            "top_k": 6,
        }
    )

    assert state["answer"].startswith("You're welcome!")
    assert retriever.queries == []
    assert len(smalltalk.calls) == 1


def test_first_turn_technical_question_skips_rewrite():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=FakeGrader(),
        llm=FakeLLM(),
        rewrite_llm=ExplodingLLM(),
    )

    graph.invoke({"question": "what is the formula of SSIM?", "history": [], "top_k": 6})

    assert retriever.queries == ["what is the formula of SSIM?"]


def test_follow_up_is_rewritten_before_retrieval():
    retriever = FakeRetriever()
    rewrite_llm = JsonLLM(_rewrite_reply())
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=True),
        grader=FakeGrader(),
        llm=FakeLLM(),
        rewrite_llm=rewrite_llm,
    )

    history = [
        {"sender": "human", "message": "mémoires sur les réseaux de neurones ?"},
        {"sender": "ai", "message": "Voici quelques rapports…"},
    ]
    state = graph.invoke(
        {"question": "et pour 2023 ?", "history": history, "top_k": 6}
    )

    assert retriever.queries == ["réseaux de neurones 2023"]
    assert state["standalone_query"] == "réseaux de neurones 2023"
    assert "Fake LLM answer" in state["answer"]


def test_standalone_question_with_history_skips_rewrite():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=FakeGrader(),
        llm=FakeLLM(),
        rewrite_llm=ExplodingLLM(),
    )

    history = [{"sender": "human", "message": "question précédente"}]
    graph.invoke(
        {"question": "Explique la méthode de segmentation.", "history": history, "top_k": 6}
    )

    assert retriever.queries == ["Explique la méthode de segmentation."]


def test_bare_year_follow_up_stays_a_content_question():
    retriever = FakeRetriever()
    rewrite_llm = JsonLLM(_rewrite_reply(filiere=None, year=2023))
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=True),
        grader=FakeGrader(),
        llm=FakeLLM(),
        rewrite_llm=rewrite_llm,
    )

    history = [{"sender": "human", "message": "mémoires sur les réseaux ?"}]
    state = graph.invoke(
        {"question": "et pour 2023 ?", "history": history, "top_k": 6}
    )

    assert state["route"] == "rag"
    assert retriever.queries == ["réseaux de neurones 2023"]
    assert retriever.filters == []


def test_insufficient_context_abstains_without_generation():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=FakeGrader(GateDecision((), False, None)),
        llm=ExplodingLLM(),
        rewrite_llm=None,
        rewrite_enabled=False,
    )

    state = graph.invoke(
        {"question": "question hors corpus", "history": [], "top_k": 6}
    )

    assert state["answer"] == NO_CONTEXT_ANSWER
    assert state["relevant"] == []
    assert state["citation_index"] is None

    english = graph.invoke(
        {"question": "What is quantum computing?", "history": [], "top_k": 6}
    )
    assert english["answer"].startswith("I couldn't find")


def test_citation_index_is_relative_to_filtered_results():
    retriever = FakeRetriever(chunks=[CHUNK_1, CHUNK_2])
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=FakeGrader(GateDecision((1,), True, 1)),
        llm=FakeLLM(),
        rewrite_llm=None,
        rewrite_enabled=False,
    )

    state = graph.invoke({"question": "question", "history": [], "top_k": 6})

    assert [chunk["id"] for chunk in state["relevant"]] == ["2:c:0"]
    assert state["citation_index"] == 0


def test_metadata_route_requires_an_explicit_selector():
    retriever = FakeRetriever(
        documents=[
            {
                "document_id": 7,
                "title": "Rapport GEE",
                "author": "A. Étudiant",
                "year": 2024,
                "filiere": "GEE",
                "encadrant": "B. Professeur",
                "company": None,
                "keywords": None,
            }
        ]
    )
    rewrite_llm = JsonLLM(_rewrite_reply(filiere="GEE", year=2024))
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=ExplodingGrader(),
        llm=FakeLLM(),
        rewrite_llm=rewrite_llm,
    )

    state = graph.invoke(
        {"question": "mémoires de GEE 2024 ?", "history": [], "top_k": 6}
    )

    assert retriever.queries == []
    assert retriever.filters == [{"filiere": "GEE", "year": 2024}]
    assert state["route"] == "metadata"
    assert "Fake LLM answer" in state["answer"]


def test_decisions_disabled_falls_back_to_single_shot():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=ExplodingJudge(),
        grader=ExplodingGrader(),
        llm=FakeLLM(),
        rewrite_llm=None,
        decisions_enabled=False,
        rewrite_enabled=False,
    )

    state = graph.invoke({"question": "question", "history": [], "top_k": 6})

    assert retriever.queries == ["question"]
    assert state["route"] == "rag"
    assert "Fake LLM answer" in state["answer"]


def test_plan_graph_stops_before_generation():
    retriever = FakeRetriever()
    graph = build_chat_graph(
        retriever=retriever,
        judge=FakeJudge(needs_context=False),
        grader=FakeGrader(GateDecision((0,), True, 0)),
        llm=ExplodingLLM(),
        rewrite_llm=None,
        rewrite_enabled=False,
        generate=False,
    )

    state = graph.invoke({"question": "question", "history": [], "top_k": 6})

    assert state["sufficient"] is True
    assert state["relevant"][0]["id"] == "1:c:0"
    assert "answer" not in state
