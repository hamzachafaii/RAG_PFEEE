"""Jev decision layer backed by the OpenRouter Decisions API.

``typesafe/jev-1.14`` answers typed questions (``choice``, ``noul``, ``score``)
with probabilities instead of generating prose. It is used for two decisions
that cannot block a valid question:

* **rewrite signal** — does the latest message depend on previous turns?
* **grading** — which retrieved passages help, and which one should be cited?

It deliberately does *not* decide whether a message is "on topic" before
retrieval: with no corpus evidence that call is guesswork and can refuse valid
technical questions. The post-retrieval grader is the only place allowed to
decide that the corpus cannot answer.

Everything here is fail-open: timeouts, HTTP errors, refusals and malformed
payloads produce the baseline decision, so ``POST /chat`` never fails because
the decision layer is unavailable.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Optional

from ..config import Settings, settings
from .metadata import declared_filiere

logger = logging.getLogger(__name__)

# Jev switches to a slower, less accurate long-context mode above ~32 KB.
_MAX_STATE_CHARS = 24_000
_MAX_TURN_CHARS = 800
_MAX_PASSAGE_CHARS = 900

FILIERE_CONFIDENCE_THRESHOLD = 0.6
# ENSAM has no biomedical filière: clinical/medical reports go to UNKNOWN so
# the admin can decide, instead of being labelled IATD just because they use AI.
BIOMEDICAL_THRESHOLD = 0.6

# Jev `choice` criteria. The full names and keywords are what make the
# classification usable; keep them close to the official programmes.
FILIERE_DESCRIPTIONS: dict[str, str] = {
    "IATD": (
        "Intelligence Artificielle et Technologie de Données — artificial "
        "intelligence, machine learning, deep learning, neural networks, NLP, "
        "computer vision, data science, big data."
    ),
    "GED": (
        "Génie Électro-Mécanique, Digitalisation Industrielle — "
        "electromechanical systems, electrical machines, industrial "
        "digitalisation, automation, Industry 4.0, PLC, digital twin, "
        "embedded control."
    ),
    "CIVIL": (
        "Génie Civil — structures, concrete, geotechnics, hydraulics, "
        "construction, roads, bridges, building materials."
    ),
    "GEE": (
        "Génie Électrique et Électronique — circuits, power systems, "
        "electrical machines, energy conversion, electronics, signal "
        "processing, embedded systems, control."
    ),
    "GIP": (
        "Génie Industriel Productique — industrial engineering, production "
        "systems, manufacturing, lean, scheduling, quality, supply chain, "
        "automation."
    ),
    "GI-ILSI": (
        "Génie Informatique — Ingénierie Logicielle et Systèmes "
        "d'Information — software engineering, databases, web, information "
        "systems, networks, cybersecurity, cloud."
    ),
    "GME": (
        "Génie Mécanique Énergétique — thermodynamics, energy systems, heat "
        "transfer, fluid mechanics, engines, turbines, renewable energy."
    ),
    "GMP": (
        "Génie Mécanique et Productique — mechanical design, manufacturing, "
        "machining, CAD/CAM, production, materials."
    ),
    "GMS": (
        "Génie Mécanique et Structures — mechanics of materials, structures, "
        "vibration, finite elements, structural design."
    ),
    "GM-CISM": (
        "Génie Mécanique — Conception et Industrialisation des Systèmes "
        "Mécaniques — mechanical design, product development, "
        "industrialisation, assembly systems, CAD, manufacturing processes."
    ),
    "UNKNOWN": (
        "The report does not clearly belong to any filière, is "
        "interdisciplinary, or the text is insufficient."
    ),
}


@dataclass(frozen=True)
class GateDecision:
    # Indices into the retrieved results, kept in retrieval order.
    relevant: tuple[int, ...]
    sufficient: bool
    citation: Optional[int]


@dataclass(frozen=True)
class FiliereDecision:
    filiere: str
    confidence: float = 0.0


@dataclass(frozen=True)
class JudgeDecision:
    needs_context: bool = True
    conversational: bool = False


def _answers(payload: Any) -> dict:
    """Return the ``answers`` map, tolerating both wrapped and flat payloads."""
    if not isinstance(payload, dict):
        return {}
    answers = payload.get("answers")
    if isinstance(answers, dict):
        return answers
    return payload


def _probability(answer: Any) -> float:
    """Read a ``noul`` probability, clamped to [0, 1]."""
    if not isinstance(answer, dict) or answer.get("type") == "refusal":
        return 0.0
    try:
        value = float(answer.get("noul", 0.0))
    except (TypeError, ValueError):
        return 0.0
    return min(1.0, max(0.0, value))


# ENSAM has no biomedical filière. A strong clinical/medical signal sends the
# document to UNKNOWN instead of IATD just because the method is deep learning.
_BIOMEDICAL_STRONG = re.compile(
    r"\b(patient|patients|clinical|clinician|diagnosis|diagnostic|medical|"
    r"biomedical|anatomy|anatomical|physiolog\w*|lesion|tumou?r|cancer|"
    r"carcinoma|glioma|retina|retinal|fundus|platelet|connectome|"
    r"an(?:a)?esthe\w*|surg\w*|histolog\w*|patholog\w*|radiology|"
    r"radiologist|breast)\b",
    re.IGNORECASE,
)
_BIOMEDICAL_WEAK = re.compile(
    r"\b(brain|cardiac|mri|magnetic resonance|computed tomography)\b",
    re.IGNORECASE,
)


def looks_biomedical(text: str) -> bool:
    """Whether the report is clinical/biomedical rather than engineering."""
    if not text:
        return False
    if _BIOMEDICAL_STRONG.search(text):
        return True
    weak = {match.group(0).casefold() for match in _BIOMEDICAL_WEAK.finditer(text)}
    return len(weak) >= 2


def gate_from_answers(
    answers: dict,
    count: int,
    threshold: float = 0.5,
) -> GateDecision:
    """Parse passage relevance, sufficiency and the citation choice."""
    if count <= 0:
        return GateDecision((), False, None)

    probabilities = [
        _probability(answers.get(f"passage_{index + 1}"))
        for index in range(count)
    ]
    relevant = tuple(
        index for index, score in enumerate(probabilities) if score >= threshold
    )

    # Sufficiency is driven by per-passage relevance only. A holistic
    # "answerable" question vetoed valid multi-part questions: a passage with
    # the SSIM formula scored 0.89 while "answerable" scored 0.30 because the
    # question also mentioned "the display". Generation already tells the model
    # to say which part the passages do not cover.
    sufficient = bool(relevant)

    citation: Optional[int] = None
    choice = answers.get("citation")
    if isinstance(choice, dict):
        selected = choice.get("choice")
        if isinstance(selected, str) and selected.startswith("passage_"):
            try:
                index = int(selected.split("_", 1)[1]) - 1
            except ValueError:
                index = -1
            if 0 <= index < count and index in relevant:
                citation = index

    # Jev may pick "none" while still finding relevant passages: cite the most
    # relevant one rather than leaving the answer without a source.
    if citation is None and relevant:
        citation = max(relevant, key=lambda index: probabilities[index])

    if not sufficient:
        return GateDecision(relevant, False, None)
    return GateDecision(relevant, True, citation)


def filiere_from_answers(
    answers: dict,
    threshold: float = FILIERE_CONFIDENCE_THRESHOLD,
) -> FiliereDecision:
    """Parse a filière ``choice``; low confidence becomes ``UNKNOWN``."""
    answer = answers.get("filiere")
    if not isinstance(answer, dict) or answer.get("type") == "refusal":
        return FiliereDecision("UNKNOWN", 0.0)

    choice = answer.get("choice")
    try:
        confidence = float(answer.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0

    biomedical = _probability(answers.get("biomedical"))
    if biomedical >= BIOMEDICAL_THRESHOLD:
        return FiliereDecision("UNKNOWN", max(confidence, biomedical))

    if (
        choice not in FILIERE_DESCRIPTIONS
        or choice == "UNKNOWN"
        or confidence < threshold
    ):
        return FiliereDecision("UNKNOWN", confidence)
    return FiliereDecision(choice, confidence)


def _conversation_state(
    message: str,
    history: Optional[list] = None,
) -> str:
    """Flatten the recent turns into one ``state`` string."""
    lines: list[str] = []
    for turn in (history or [])[-6:]:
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
        lines.append(f"{role}: {text[:_MAX_TURN_CHARS]}")

    conversation = "\n".join(lines) or "(no previous turns)"
    state = (
        f"Conversation so far:\n{conversation}\n\n"
        f"Latest user message:\n{message.strip()}"
    )
    return state[:_MAX_STATE_CHARS]


class JevDecisionClient:
    """Thin client for ``POST /api/alpha/decisions``.

    A single instance can serve as both router and grader; it holds no mutable
    state, so it is safe to share across FastAPI threads.
    """

    def __init__(self, cfg: Settings = settings) -> None:
        self.cfg = cfg
        self.model = cfg.decision_model
        self.url = cfg.decision_base_url
        self.threshold = float(cfg.decision_threshold)
        self.enabled = bool(cfg.decision_enabled and cfg.decision_api_key)

    # ------------------------------------------------------------------ #
    # Transport
    # ------------------------------------------------------------------ #
    def _client(self):
        """HTTP client that trusts the OS certificate store when possible."""
        try:
            from .llm import _system_trust_http_client

            client = _system_trust_http_client(timeout=self.cfg.decision_timeout)
            if client is not None:
                return client
        except Exception:  # pragma: no cover - optional dependency
            pass
        import httpx

        return httpx.Client(timeout=self.cfg.decision_timeout)

    def _ask(self, state: str, questions: dict) -> dict:
        """POST one Decisions request and return its ``answers`` map."""
        import httpx

        body = {
            "model": self.model,
            "state": state,
            "questions": questions,
        }
        headers = {
            "Authorization": f"Bearer {self.cfg.decision_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:8000",
            "X-Title": "University RAG",
        }

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                with self._client() as client:
                    response = client.post(self.url, json=body, headers=headers)
                    response.raise_for_status()
                    return _answers(response.json())
            except Exception as exc:  # pragma: no cover - network dependent
                last_error = exc
                if attempt == 0:
                    time.sleep(0.2)
        raise RuntimeError(f"Jev decision request failed: {last_error}")

    # ------------------------------------------------------------------ #
    # Decisions
    # ------------------------------------------------------------------ #
    def judge(
        self,
        message: str,
        history: Optional[list] = None,
    ) -> JudgeDecision:
        """Whether the message needs history, and whether it is small talk.

        Both questions share one Decisions request, so an acknowledgment like
        "ok thank you" is caught here instead of being sent to retrieval. A
        wrong answer is harmless: a false ``conversational`` only skips
        retrieval for a message that would have abstained anyway.
        """
        if not self.enabled:
            return JudgeDecision(True, False)

        questions = {
            "needs_context": {
                "type": "noul",
                "instructions": (
                    "Does the latest user message depend on the previous turns "
                    "to be understood? Examples: pronouns ('qui l'a encadre ?'), "
                    "ellipsis ('et pour 2023 ?'), 'le premier', 'celui-ci'. "
                    "A message that starts a new topic is independent."
                ),
                "criteria": {
                    "true": "It refers back to something said earlier.",
                    "false": "It is understandable on its own.",
                },
            },
            "conversational": {
                "type": "noul",
                "instructions": (
                    "Is the latest message ONLY a greeting, thanks or "
                    "acknowledgment — 'ok', 'got it', 'great', 'merci' — and "
                    "asks no question at all, about the documents or anything "
                    "else?"
                ),
                "criteria": {
                    "true": "Purely social/acknowledgment; it asks nothing.",
                    "false": (
                        "It asks a question (about the documents or anything "
                        "else), even a short one."
                    ),
                },
            },
        }
        try:
            answers = self._ask(
                _conversation_state(message, history), questions
            )
            return JudgeDecision(
                needs_context=_probability(answers.get("needs_context")) >= 0.5,
                conversational=_probability(answers.get("conversational")) >= 0.5,
            )
        except Exception as exc:  # pragma: no cover - network dependent
            logger.warning("Jev context check failed, rewriting: %s", exc)
            return JudgeDecision(True, False)

    def classify_filiere(
        self,
        text: str,
        threshold: float = FILIERE_CONFIDENCE_THRESHOLD,
    ) -> FiliereDecision:
        """Place a report in one filière, or ``UNKNOWN``.

        An explicit code/full name on the cover page wins. Otherwise Jev picks
        among the labelled filières; a confidence below ``threshold`` becomes
        ``UNKNOWN`` so the admin can review it instead of a silent default.
        """
        declared = declared_filiere(text)
        if declared:
            return FiliereDecision(declared, 1.0)
        if looks_biomedical(text):
            return FiliereDecision("UNKNOWN", 1.0)

        state = (text or "").strip()[:_MAX_STATE_CHARS]
        if not state or not self.enabled:
            return FiliereDecision("UNKNOWN", 0.0)

        questions = {
            "biomedical": {
                "type": "noul",
                "instructions": (
                    "Is this a biomedical or clinical report — patients, "
                    "diagnosis, medical imaging, anatomy or physiology — "
                    "rather than an engineering report from an ENSAM field?"
                ),
                "criteria": {
                    "true": "It is biomedical or clinical research.",
                    "false": (
                        "It is an engineering/research report in an ENSAM "
                        "field (AI, civil, electrical, mechanical, industrial, "
                        "software)."
                    ),
                },
            },
            "filiere": {
                "type": "choice",
                "instructions": (
                    "Classify this research report into exactly one filière "
                    "using its title, abstract and keywords. Choose UNKNOWN "
                    "when the evidence is insufficient or several filières "
                    "apply equally."
                ),
                "criteria": FILIERE_DESCRIPTIONS,
            },
        }
        try:
            answers = self._ask(state, questions)
            return filiere_from_answers(answers, threshold)
        except Exception as exc:  # pragma: no cover - network dependent
            logger.warning("Jev filière classification failed: %s", exc)
            return FiliereDecision("UNKNOWN", 0.0)

    def grade(
        self,
        question: str,
        results: list,
    ) -> GateDecision:
        """Score each passage and pick the passage to cite."""
        count = len(results)
        if count <= 0:
            return GateDecision((), False, None)
        if not self.enabled:
            return GateDecision(tuple(range(count)), True, 0)

        blocks: list[str] = []
        for index, item in enumerate(results, start=1):
            metadata = (
                item.get("metadata")
                if isinstance(item, dict)
                else getattr(item, "metadata", None)
            ) or {}
            text = (
                item.get("text")
                if isinstance(item, dict)
                else getattr(item, "text", "")
            ) or ""
            title = metadata.get("title") or metadata.get("document1") or "Document"
            page = metadata.get("page")
            location = f", page {page}" if page not in (None, "") else ""
            blocks.append(
                f"Passage {index} — {title}{location}:\n"
                f"{str(text).strip()[:_MAX_PASSAGE_CHARS]}"
            )

        state = (
            f"Question:\n{question.strip()}\n\n"
            + "\n\n".join(blocks)
        )[:_MAX_STATE_CHARS]

        questions: dict[str, Any] = {}
        for index in range(1, count + 1):
            questions[f"passage_{index}"] = {
                "type": "noul",
                "instructions": (
                    f"Does Passage {index} contain information that helps "
                    "answer the question?"
                ),
                "criteria": {
                    "true": "The passage has facts relevant to the question.",
                    "false": "The passage does not help answer the question.",
                },
            }

        citation_criteria = {
            f"passage_{index}": (
                f"Passage {index} is the single best source to cite."
            )
            for index in range(1, count + 1)
        }
        citation_criteria["none"] = "No passage should be cited."
        questions["citation"] = {
            "type": "choice",
            "instructions": "Which single passage should the answer cite?",
            "criteria": citation_criteria,
        }

        try:
            answers = self._ask(state, questions)
            return gate_from_answers(answers, count, self.threshold)
        except Exception as exc:  # pragma: no cover - network dependent
            logger.warning("Jev grading failed, keeping all passages: %s", exc)
            return GateDecision(tuple(range(count)), True, 0)
