"""Turn a follow-up message into a standalone retrieval query.

Jev only returns typed decisions, so this step uses a small chat model. The
rewrite is fail-open: any timeout, malformed JSON or invented filter falls back
to the user's raw message.

Metadata filters are extracted in the same call because the ``metadata`` route
needs them to build an exact SQL query ("reports from GEE in 2024" should not
go through cosine search).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Optional

from .llm import LLMProvider
from .metadata import FILIERES, valid_filiere, valid_year

logger = logging.getLogger(__name__)

MAX_QUERY_CHARS = 500
MAX_NAME_CHARS = 160

_SYSTEM_PROMPT = (
    "You prepare search queries for a university corpus of thesis and research "
    "reports. Return ONLY a JSON object, no markdown, with exactly these keys: "
    "query, filiere, year, encadrant, author.\n"
    "- query: a standalone search query that resolves pronouns and ellipsis "
    "from the conversation. Keep the user's language. Never answer the "
    "question and never add facts.\n"
    f"- filiere: one of {', '.join(FILIERES)}, or null.\n"
    "- year: a four-digit integer, or null.\n"
    "- encadrant / author: names stated in the conversation, or null. Never "
    "invent a person.\n"
    "If the latest message is already self-contained, return it as query. If "
    "it starts a new topic unrelated to the previous turns, ignore those turns "
    "when building the query."
)


@dataclass(frozen=True)
class Rewrite:
    query: str
    filiere: Optional[str] = None
    year: Optional[int] = None
    encadrant: Optional[str] = None
    author: Optional[str] = None

    def filters(self) -> dict:
        """Structured filters, dropping empty values."""
        return {
            key: value
            for key, value in {
                "filiere": self.filiere,
                "year": self.year,
                "encadrant": self.encadrant,
                "author": self.author,
            }.items()
            if value
        }


def _extract_json(text: str) -> Optional[dict]:
    """Read the first JSON object from a model reply."""
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _clean_name(value) -> Optional[str]:
    if value is None or isinstance(value, (bool, int, float)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip(" .,;:-")
    if not text or text.lower() in {"null", "none", "n/a", "inconnu"}:
        return None
    return text[:MAX_NAME_CHARS]


def rewrite_from_payload(payload: Optional[dict], message: str) -> Rewrite:
    """Validate a model payload, falling back to the raw message."""
    if not isinstance(payload, dict):
        return Rewrite(message)

    query = payload.get("query")
    query = (
        re.sub(r"\s+", " ", str(query)).strip()
        if isinstance(query, str)
        else ""
    )
    if not query:
        query = message

    return Rewrite(
        query=query[:MAX_QUERY_CHARS],
        filiere=valid_filiere(payload.get("filiere")) or None,
        year=valid_year(payload.get("year")) or None,
        encadrant=_clean_name(payload.get("encadrant")),
        author=_clean_name(payload.get("author")),
    )


def build_rewrite_messages(
    message: str,
    history: Optional[list] = None,
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _SYSTEM_PROMPT}
    ]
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
        messages.append({"role": role, "content": text[:1000]})

    messages.append(
        {
            "role": "user",
            "content": f"Latest message:\n{message.strip()}\n\nReturn the JSON.",
        }
    )
    return messages


def rewrite_query(
    llm: LLMProvider,
    message: str,
    history: Optional[list] = None,
) -> Rewrite:
    """Return a validated standalone query; never raises."""
    try:
        reply = llm.chat(build_rewrite_messages(message, history))
    except Exception as exc:  # pragma: no cover - provider dependent
        logger.warning("Query rewrite failed, using the raw message: %s", exc)
        return Rewrite(message)
    return rewrite_from_payload(_extract_json(reply), message)
