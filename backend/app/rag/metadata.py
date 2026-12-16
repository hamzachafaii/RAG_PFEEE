"""Metadata validation and merge helpers for ingested documents."""

from __future__ import annotations

import re
import unicodedata

FILIERES: tuple[str, ...] = (
    "IATD",
    "GED",
    "CIVIL",
    "GEE",
    "GIP",
    "GI-ILSI",
    "GME",
    "GMP",
    "GMS",
    "GM-CISM",
    "UNKNOWN",
)
DEFAULT_FILIERE = "UNKNOWN"
MIN_YEAR = 1900
MAX_YEAR = 2100

_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")

# A filière code printed on a cover page. Codes are the strongest signal.
_CODE_RE = re.compile(
    r"\b(IATD|GED|CIVIL|GEE|GIP|GI[-\s]?ILSI|GME|GMP|GMS|GM[-\s]?CISM)\b",
    re.IGNORECASE,
)

# Full names as they appear on a cover page. Specific multi-word names are
# checked first; a generic word is only used when no specific name matched
# (so "Génie Mécanique et Productique" does not also hit "Productique").
_DECLARED_PHRASES: tuple[tuple[str, str], ...] = (
    ("conception et industrialisation des systemes mecaniques", "GM-CISM"),
    ("genie mecanique et productique", "GMP"),
    ("genie mecanique et structures", "GMS"),
    ("mecanique energetique", "GME"),
    ("genie electro-mecanique", "GED"),
    ("electro-mecanique", "GED"),
    ("digitalisation industrielle", "GED"),
    ("genie electrique et electronique", "GEE"),
    ("genie electrique", "GEE"),
    ("genie civil", "CIVIL"),
    ("intelligence artificielle", "IATD"),
    ("technologie de donnees", "IATD"),
    ("ingenierie logicielle", "GI-ILSI"),
    ("systemes d'information", "GI-ILSI"),
    ("genie industriel", "GIP"),
)
_GENERIC_PHRASES: tuple[tuple[str, str], ...] = (
    ("productique", "GIP"),
)


def _fold(text: str) -> str:
    """Lowercase and strip accents so cover-page names match reliably."""
    normalized = unicodedata.normalize("NFKD", text or "")
    ascii_text = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return re.sub(r"\s+", " ", ascii_text.casefold())


def _normalize_code(code: str) -> str:
    return re.sub(r"\s+", "-", code.upper())


def declared_filiere(text: str) -> str | None:
    """Return the filière explicitly printed in the text, if unambiguous.

    Used before the Jev classifier: a cover page that says "Filière : Génie
    Civil" should not depend on a model. Returns ``None`` when nothing is
    declared or when several different filières are mentioned.
    """
    if not text:
        return None

    codes = {
        _normalize_code(match.group(1)) for match in _CODE_RE.finditer(text)
    }
    if len(codes) == 1:
        return next(iter(codes))
    if len(codes) > 1:
        return None

    folded = _fold(text)
    specific = {code for phrase, code in _DECLARED_PHRASES if phrase in folded}
    if len(specific) == 1:
        return next(iter(specific))
    if len(specific) > 1:
        return None

    generic = {code for phrase, code in _GENERIC_PHRASES if phrase in folded}
    if len(generic) == 1:
        return next(iter(generic))
    return None


def as_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    if isinstance(value, dict):
        return ""
    text = str(value).replace("\x00", " ")
    return re.sub(r"\s+", " ", text).strip()


def valid_year(value) -> int:
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        year = int(value)
    else:
        text = str(value).strip()
        match = _YEAR_RE.search(text)
        if match:
            year = int(match.group(1))
        else:
            try:
                year = int(float(text))
            except (TypeError, ValueError):
                return 0
    return year if MIN_YEAR <= year <= MAX_YEAR else 0


def valid_filiere(value) -> str:
    text = as_str(value).upper()
    if not text:
        return ""
    compact = re.sub(r"\s+", " ", text)
    for candidate in (
        compact,
        compact.replace(" ", "-"),
        compact.replace("_", "-"),
        compact.replace("_", " "),
    ):
        if candidate in FILIERES:
            return candidate
    return ""


def normalize_keywords(value, limit: int = 12) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items: list = re.split(r"[,;]", value)
    elif isinstance(value, (list, tuple, set)):
        items = []
        for item in value:
            if isinstance(item, str):
                items.extend(re.split(r"[,;]", item))
            elif item is not None and not isinstance(item, (dict, list, tuple, set)):
                items.append(str(item))
    else:
        items = [str(value)]

    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = as_str(item).strip(" .;,-")
        if not text:
            continue
        if len(text) > 40:
            text = " ".join(text.split()[:5])[:40].strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def merge_existing(proposal: dict, existing: dict | None) -> dict:
    """Fill only empty proposal fields from already-known metadata."""
    if not isinstance(existing, dict) or not existing:
        return proposal
    merged = dict(proposal)
    for field in ("title", "author", "encadrant", "company"):
        if not merged.get(field):
            merged[field] = as_str(existing.get(field))[:300]
    if not merged.get("filiere"):
        merged["filiere"] = valid_filiere(existing.get("filiere"))
    if not merged.get("year"):
        merged["year"] = valid_year(existing.get("year"))
    if not merged.get("keywords"):
        merged["keywords"] = normalize_keywords(existing.get("keywords"))
    return merged


def finalize(data: dict) -> dict:
    """Return validated metadata with safe defaults."""
    return {
        "title": as_str(data.get("title"))[:300],
        "author": as_str(data.get("author"))[:200],
        "year": valid_year(data.get("year")),
        "filiere": valid_filiere(data.get("filiere")) or DEFAULT_FILIERE,
        "encadrant": as_str(data.get("encadrant"))[:200],
        "company": as_str(data.get("company"))[:200],
        "keywords": normalize_keywords(data.get("keywords")),
    }
