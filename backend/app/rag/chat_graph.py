"""Decision-aware chat graph: guard → judge → prepare → retrieve → grade → generate.

There is deliberately **no pre-retrieval topic routing**. A model that cannot
see the corpus must not decide whether a question is legitimate: doing so
refused valid technical questions (the SSIM case) and misreads topic changes
inside a conversation. The only pre-retrieval decisions here are:

* a deterministic greeting regex (no model, no false positives on questions);
* ``needs_context`` (a wrong answer costs one rewrite, never a refusal);
* metadata vs. vector retrieval, derived from explicit filters that the rewrite
  extracted — never from a model guessing the topic.

The post-retrieval grader is the only place allowed to conclude that the
corpus cannot answer.

    START → guard ─ greeting → smalltalk → END
                   └ otherwise → judge → prepare
                        ├─ rag      → retrieve (pgvector) → grade ─┬─ sufficient → generate
                        │                                           └─ not        → abstain
                        └─ metadata → SQL search on documents → generate
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any, Optional, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from ..config import Settings, settings
from .chat import detect_language, generate_answer, no_context_answer
from .decision import GateDecision, JevDecisionClient, JudgeDecision
from .llm import LLMProvider, get_chat_llm, get_rewrite_llm
from .metadata import FILIERES
from .rewrite import Rewrite, rewrite_query
from .store import get_retrieval_index

logger = logging.getLogger(__name__)

ROUTE_RAG = "rag"
ROUTE_METADATA = "metadata"

CHITCHAT_ANSWER = (
    "Bonjour ! Je suis l'assistant des mémoires et rapports de recherche de "
    "l'université. Posez-moi une question sur leur contenu, ou demandez par "
    "exemple les rapports d'une filière ou d'une année."
)
_CHITCHAT_ANSWERS = {
    "fr": CHITCHAT_ANSWER,
    "en": (
        "Hello! I'm the assistant for the university's research reports and "
        "theses. Ask me about their content, or ask for reports from a field "
        "or a year."
    ),
}
CHITCHAT_BILINGUAL = (
    "Bonjour ! / Hello! Posez-moi une question sur les mémoires et rapports "
    "indexés / Ask me about the indexed reports."
)


def chitchat_answer(question: str = "") -> str:
    """Greeting reply in the language of the message."""
    return _CHITCHAT_ANSWERS.get(detect_language(question), CHITCHAT_BILINGUAL)


SMALLTALK_SYSTEM_PROMPT = (
    "You are the academic assistant for ENSAM-PFE's research reports. The "
    "user is greeting you, thanking you, or acknowledging your previous "
    "answer; they are not asking about the documents. Reply briefly (one or "
    "two sentences) in the user's language, naturally, and invite their next "
    "question about the indexed reports. Do not invent facts, do not cite "
    "documents, and do not answer from general knowledge."
)


def smalltalk_reply(
    llm: Optional[LLMProvider],
    question: str,
    history: Optional[list] = None,
) -> str:
    """Natural small-talk reply from the cheap model, falling back to canned."""
    if llm is None:
        return chitchat_answer(question)

    messages: list[dict[str, str]] = [
        {"role": "system", "content": SMALLTALK_SYSTEM_PROMPT}
    ]
    for turn in (history or [])[-4:]:
        if isinstance(turn, dict):
            sender = turn.get("sender") or turn.get("role") or "human"
            text = turn.get("message") or turn.get("content") or ""
        else:
            sender = getattr(turn, "sender", "human")
            text = getattr(turn, "message", "")
        text = str(text or "").strip()
        if not text:
            continue
        role = "assistant" if sender in {"ai", "assistant"} else "user"
        messages.append({"role": role, "content": text[:800]})
    messages.append({"role": "user", "content": question})

    try:
        reply = (llm.chat(messages) or "").strip()
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning("Smalltalk reply failed: %s", exc)
        reply = ""
    return reply or chitchat_answer(question)

# Anchored on purpose: "bonjour, quelle est la formule de SSIM ?" is a question,
# not small talk. A message made only of these tokens ("ok thank you",
# "great, thanks", "merci beaucoup") is social and skips retrieval.
_SMALLTALK_TOKEN = (
    r"(?:bonjour|bonsoir|salut|coucou|hello|hi|hey|good|morning|evening|"
    r"merci|beaucoup|thanks|thank|thankyou|you|very|much|a|lot|"
    r"ok|okay|d'accord|parfait|super|génial|genial|great|nice|cool|"
    r"got|it|understood|i|see|ça|ca|marche|très|tres|bien)"
)
_GREETING_RE = re.compile(
    rf"^\s*{_SMALLTALK_TOKEN}(?:[\s,!.]+{_SMALLTALK_TOKEN})*[\s!.,;?]*$",
    re.IGNORECASE,
)

# Cues that a rewrite might extract metadata filters. They only decide whether
# the rewrite model runs; they never route or refuse on their own.
_METADATA_CUES = (
    "liste",
    "lister",
    "combien",
    "quels",
    "quelles",
    "encadrant",
    "encadre",
    "encadré",
    "auteur",
    "entreprise",
)
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")


def is_greeting(text: str) -> bool:
    return bool(_GREETING_RE.match(text or ""))


def looks_like_metadata_query(text: str) -> bool:
    """Cheap pre-check; a false positive only costs one rewrite call."""
    lowered = (text or "").casefold()
    if _YEAR_RE.search(lowered):
        return True
    for filiere in FILIERES:
        token = filiere.casefold()
        if token in lowered or token.replace("-", " ") in lowered:
            return True
    return any(cue in lowered for cue in _METADATA_CUES)


class ContextJudge(Protocol):
    def judge(
        self, message: str, history: Optional[list] = None
    ) -> JudgeDecision:
        ...


class Grader(Protocol):
    def grade(self, question: str, results: list) -> GateDecision:
        ...


class Retriever(Protocol):
    def query_chunks(self, query: str, n_results: int = 5) -> dict:
        ...

    def search_documents(self, **filters) -> list[dict]:
        ...


class ChatState(TypedDict, total=False):
    question: str
    history: list
    top_k: int
    greeting: bool
    needs_context: bool
    conversational: bool
    route: str
    standalone_query: str
    filters: dict
    results: list
    relevant: list
    sufficient: bool
    answer: str
    citation_index: Optional[int]


def chunks_from_query(raw: dict) -> list[dict]:
    """Convert the ``ids/documents/metadatas/distances`` shape to chunks."""
    ids = (raw.get("ids") or [[]])[0] or []
    documents = (raw.get("documents") or [[]])[0] or []
    metadatas = (raw.get("metadatas") or [[]])[0] or []
    distances = (raw.get("distances") or [[]])[0] or []

    results: list[dict] = []
    for index, chunk_id in enumerate(ids):
        distance = distances[index] if index < len(distances) else None
        results.append(
            {
                "id": str(chunk_id),
                "text": documents[index] if index < len(documents) else "",
                "metadata": metadatas[index] if index < len(metadatas) else {},
                "distance": distance,
                "score": (1.0 - distance)
                if isinstance(distance, (int, float))
                else None,
            }
        )
    return results


def document_to_chunk(row: dict) -> dict:
    """Render a ``documents`` row as a citable chunk for generation."""
    title = row.get("title") or row.get("name") or "Document"
    details: list[str] = []
    for label, key in (
        ("Auteur", "author"),
        ("Année", "year"),
        ("Filière", "filiere"),
        ("Encadrant", "encadrant"),
        ("Entreprise", "company"),
        ("Mots-clés", "keywords"),
    ):
        value = row.get(key)
        if value:
            details.append(f"{label} : {value}")

    text = title if not details else f"{title}. " + " · ".join(details)
    return {
        "id": f"doc:{row.get('document_id')}",
        "text": text,
        "metadata": {
            "document_id": row.get("document_id"),
            "title": title,
            "author": row.get("author") or "",
            "year": row.get("year"),
            "filiere": row.get("filiere") or "",
            "encadrant": row.get("encadrant") or "",
            "company": row.get("company") or "",
            "keywords": row.get("keywords") or "",
            "page": None,
        },
        "distance": None,
        "score": None,
    }


def build_chat_graph(
    *,
    retriever: Retriever,
    judge: Optional[ContextJudge] = None,
    grader: Optional[Grader] = None,
    llm: LLMProvider,
    rewrite_llm: Optional[LLMProvider] = None,
    smalltalk_llm: Optional[LLMProvider] = None,
    decisions_enabled: bool = True,
    rewrite_enabled: bool = True,
    generate: bool = True,
):
    """Compile the chat graph.

    ``decisions_enabled=False`` skips the Jev context check and the grader,
    reproducing the single-shot pipeline (optionally with rewriting) and
    acting as the fail-open fallback when no decision model is configured.

    ``generate=False`` stops after grading/document search, returning the
    passages ready for generation. ``POST /chat/stream`` uses that plan and
    streams the LLM itself.
    """

    def guard(state: ChatState) -> dict:
        return {"greeting": is_greeting(state.get("question", ""))}

    def judge_node(state: ChatState) -> dict:
        if not decisions_enabled or judge is None:
            return {"needs_context": True, "conversational": False}
        decision = judge.judge(
            state.get("question", ""), state.get("history") or []
        )
        return {
            "needs_context": bool(decision.needs_context),
            "conversational": bool(decision.conversational),
        }

    def prepare(state: ChatState) -> dict:
        question = state.get("question", "")
        history = state.get("history") or []
        needs_context = bool(state.get("needs_context", True))
        metadata_cue = looks_like_metadata_query(question)

        should_rewrite = (
            rewrite_enabled
            and rewrite_llm is not None
            and (metadata_cue or (bool(history) and needs_context))
        )
        rewritten = (
            rewrite_query(rewrite_llm, question, history)
            if should_rewrite
            else Rewrite(question)
        )
        filters = rewritten.filters()

        # Metadata lookup needs an explicit selector (filiere/supervisor/
        # author). A bare year is not enough: "et pour 2023 ?" is a content
        # follow-up, so it stays on vector retrieval.
        route = (
            ROUTE_METADATA
            if any(filters.get(key) for key in ("filiere", "encadrant", "author"))
            else ROUTE_RAG
        )
        return {
            "route": route,
            "standalone_query": rewritten.query,
            "filters": filters,
        }

    def retrieve(state: ChatState) -> dict:
        query = state.get("standalone_query") or state.get("question", "")
        try:
            raw = retriever.query_chunks(
                query, n_results=state.get("top_k") or 6
            )
        except Exception:  # pragma: no cover - database dependent
            logger.exception("Retrieval failed")
            raw = {}
        return {"results": chunks_from_query(raw)}

    def retrieve_metadata(state: ChatState) -> dict:
        filters = {
            key: value
            for key, value in (state.get("filters") or {}).items()
            if value
        }
        try:
            if filters:
                rows = retriever.search_documents(**filters)
            else:
                rows = retriever.search_documents(
                    query=state.get("standalone_query")
                    or state.get("question", "")
                )
        except Exception:  # pragma: no cover - database dependent
            logger.exception("Metadata search failed")
            rows = []
        results = [document_to_chunk(row) for row in rows]
        return {
            "results": results,
            "relevant": results,
            "sufficient": bool(results),
            "citation_index": 0 if results else None,
        }

    def grade(state: ChatState) -> dict:
        results = state.get("results") or []
        if not decisions_enabled or grader is None or not results:
            return {
                "relevant": results,
                "sufficient": bool(results),
                "citation_index": 0 if results else None,
            }

        decision = grader.grade(
            state.get("standalone_query") or state.get("question", ""),
            results,
        )
        if not decision.sufficient or not decision.relevant:
            return {"relevant": [], "sufficient": False, "citation_index": None}

        relevant_indices = [
            index for index in decision.relevant if 0 <= index < len(results)
        ]
        if not relevant_indices:
            return {"relevant": [], "sufficient": False, "citation_index": None}

        citation = decision.citation
        citation_index = (
            relevant_indices.index(citation)
            if citation in relevant_indices
            else 0
        )
        return {
            "relevant": [results[index] for index in relevant_indices],
            "sufficient": True,
            "citation_index": citation_index,
        }

    def generate_node(state: ChatState) -> dict:
        answer = generate_answer(
            llm,
            state.get("question", ""),
            state.get("relevant") or [],
            state.get("history") or [],
        )
        return {"answer": answer}

    def abstain(state: ChatState) -> dict:
        return {
            "answer": no_context_answer(
                state.get("question", ""), state.get("history") or []
            ),
            "relevant": [],
            "sufficient": False,
            "citation_index": None,
        }

    def smalltalk(state: ChatState) -> dict:
        return {
            "answer": smalltalk_reply(
                smalltalk_llm,
                state.get("question", ""),
                state.get("history") or [],
            ),
            "results": [],
            "relevant": [],
            "sufficient": True,
            "citation_index": None,
        }

    def after_guard(state: ChatState) -> str:
        return "smalltalk" if state.get("greeting") else "judge"

    def after_judge(state: ChatState) -> str:
        return "smalltalk" if state.get("conversational") else "prepare"

    def after_prepare(state: ChatState) -> str:
        return (
            "retrieve_metadata"
            if state.get("route") == ROUTE_METADATA
            else "retrieve"
        )

    def after_grade(state: ChatState) -> str:
        return "generate" if state.get("sufficient") else "abstain"

    graph = StateGraph(ChatState)
    graph.add_node("guard", guard)
    graph.add_node("judge", judge_node)
    graph.add_node("prepare", prepare)
    graph.add_node("retrieve", retrieve)
    graph.add_node("retrieve_metadata", retrieve_metadata)
    graph.add_node("grade", grade)
    if generate:
        graph.add_node("generate", generate_node)
    graph.add_node("abstain", abstain)
    graph.add_node("smalltalk", smalltalk)

    graph.add_edge(START, "guard")
    graph.add_conditional_edges("guard", after_guard, ["smalltalk", "judge"])
    graph.add_conditional_edges("judge", after_judge, ["smalltalk", "prepare"])
    graph.add_conditional_edges(
        "prepare", after_prepare, ["retrieve", "retrieve_metadata"]
    )
    graph.add_edge("retrieve", "grade")

    if generate:
        graph.add_conditional_edges("grade", after_grade, ["generate", "abstain"])
        graph.add_edge("retrieve_metadata", "generate")
        graph.add_edge("generate", END)
    else:
        def after_grade_plan(state: ChatState) -> str:
            return END if state.get("sufficient") else "abstain"

        graph.add_conditional_edges(
            "grade", after_grade_plan, [END, "abstain"]
        )
        graph.add_edge("retrieve_metadata", END)

    graph.add_edge("abstain", END)
    graph.add_edge("smalltalk", END)

    return graph.compile()


_graph = None
_graph_lock = threading.Lock()


def _smalltalk_llm(cfg: Settings) -> Optional[LLMProvider]:
    """Cheap text model for social replies; None falls back to canned text."""
    if not cfg.rewrite_enabled:
        return None
    llm = get_rewrite_llm(cfg)
    return None if getattr(llm, "name", "") == "fake" else llm


def get_chat_graph(cfg: Settings = settings):
    """Process-wide cached graph wired to the real providers."""
    global _graph
    if _graph is None:
        with _graph_lock:
            if _graph is None:
                decision = JevDecisionClient(cfg)
                _graph = build_chat_graph(
                    retriever=get_retrieval_index(cfg),
                    judge=decision,
                    grader=decision,
                    llm=get_chat_llm(cfg),
                    rewrite_llm=get_rewrite_llm(cfg),
                    smalltalk_llm=_smalltalk_llm(cfg),
                    decisions_enabled=cfg.decision_enabled,
                    rewrite_enabled=cfg.rewrite_enabled,
                )
    return _graph


_plan_graph = None
_plan_graph_lock = threading.Lock()


def get_chat_plan_graph(cfg: Settings = settings):
    """Cached graph that stops after grading, for streaming generation."""
    global _plan_graph
    if _plan_graph is None:
        with _plan_graph_lock:
            if _plan_graph is None:
                decision = JevDecisionClient(cfg)
                _plan_graph = build_chat_graph(
                    retriever=get_retrieval_index(cfg),
                    judge=decision,
                    grader=decision,
                    llm=get_chat_llm(cfg),
                    rewrite_llm=get_rewrite_llm(cfg),
                    smalltalk_llm=_smalltalk_llm(cfg),
                    decisions_enabled=cfg.decision_enabled,
                    rewrite_enabled=cfg.rewrite_enabled,
                    generate=False,
                )
    return _plan_graph
