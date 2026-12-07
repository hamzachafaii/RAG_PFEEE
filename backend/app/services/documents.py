"""Document storage and lifecycle: PDF files, rows and vector chunks."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import psycopg
from fastapi import HTTPException, UploadFile, status

from ..config import Settings, settings
from ..db import (
    connection,
    delete_document_row,
    get_document,
    get_document_by_sha,
    update_document,
)
from ..rag.metadata import FILIERES
from ..rag.store import get_retrieval_index
from ..rag.validation import validate_pdf_bytes

DOCUMENT_SELECT = """
SELECT d.id, d.name, d.filiere, d.encadrant, d.author, d.year, d.company,
       d.status, d.metadata_mode, d.uploaded_by, d.file_path, d.file_name,
       d.file_size, d.sha256, d.uploaded_at
FROM documents d
"""

METADATA_MODES = ("auto", "manual")


class DuplicateDocumentError(Exception):
    def __init__(self, document_id: int, name: str) -> None:
        super().__init__(
            f"This PDF is already registered as document #{document_id} ({name})."
        )
        self.document_id = document_id
        self.name = name


class IngestionError(Exception):
    pass


def normalize_metadata_mode(value: Optional[str]) -> str:
    """Return ``"auto"`` or ``"manual"``; raise ``IngestionError`` otherwise."""
    mode = (value or "auto").strip().lower()
    if mode not in METADATA_MODES:
        raise IngestionError(
            "Mode de remplissage invalide : utiliser « auto » ou « manual »."
        )
    return mode


# --------------------------------------------------------------------------- #
# PDF files on disk
# --------------------------------------------------------------------------- #


def store_pdf(
    digest: str, data: bytes, cfg: Settings = settings
) -> tuple[str, Path, bool]:
    """Write the PDF to ``pdf/<sha256>.pdf``; return (relative path, path, created)."""
    cfg.pdf_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{digest}.pdf"
    target = cfg.pdf_dir / stored_name
    existed = target.exists()

    if not existed or target.stat().st_size != len(data):
        temp = target.with_name(f"{stored_name}.tmp")
        temp.write_bytes(data)
        temp.replace(target)

    return f"{cfg.pdf_dir.name}/{stored_name}", target, not existed


def resolve_stored_pdf(
    file_path: Optional[str], cfg: Settings = settings
) -> Optional[Path]:
    """Resolve a stored path and ensure it stays inside ``pdf_dir``."""
    if not file_path:
        return None
    candidate = Path(file_path)
    if not candidate.is_absolute():
        candidate = cfg.pdf_dir.parent / candidate
    try:
        resolved = candidate.resolve()
        resolved.relative_to(cfg.pdf_dir)
    except (OSError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def delete_stored_pdf(file_path: Optional[str], cfg: Settings = settings) -> None:
    path = resolve_stored_pdf(file_path, cfg)
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def resolve_document_pdf(document: dict, cfg: Settings = settings) -> Path:
    """Return the PDF path of a document row, or raise ``IngestionError``."""
    raw = document.get("file_path")
    if not raw:
        raise IngestionError(f"Document #{document['id']} has no file_path.")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = cfg.pdf_dir.parent / candidate
    try:
        resolved = candidate.resolve()
        resolved.relative_to(cfg.pdf_dir)
    except (OSError, ValueError) as exc:
        raise IngestionError(f"Invalid stored PDF path: {raw}") from exc
    if not resolved.is_file():
        raise IngestionError(f"Stored PDF not found: {resolved}")
    return resolved


# --------------------------------------------------------------------------- #
# HTTP input helpers
# --------------------------------------------------------------------------- #


def clean_required(value: Optional[str], label: str) -> str:
    cleaned = (value or "").strip().replace("\x00", " ")
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"{label} est obligatoire.")
    return cleaned


def clean_year(value: Optional[int]) -> int:
    if value is None or not (1900 <= value <= 2100):
        raise HTTPException(
            status_code=422,
            detail="L'année doit être comprise entre 1900 et 2100.",
        )
    return value


async def read_pdf_upload(
    file: UploadFile, cfg: Settings = settings
) -> tuple[str, bytes]:
    """Validate an uploaded PDF and return (original file name, bytes)."""
    filename = (file.filename or "").strip() or "document.pdf"
    content_type = (file.content_type or "").lower()
    if not filename.lower().endswith(".pdf") and content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Le fichier doit être un PDF.",
        )

    limit = cfg.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Le fichier dépasse la limite de {cfg.max_upload_mb} Mo.",
        )
    if not data:
        raise HTTPException(status_code=422, detail="Le fichier est vide.")
    return filename, data


# --------------------------------------------------------------------------- #
# Lifecycle
# --------------------------------------------------------------------------- #


def register_document_bytes(
    data: bytes,
    filename: str,
    cfg: Settings = settings,
    *,
    name: Optional[str] = None,
    author: str = "Auteur inconnu",
    year: Optional[int] = None,
    filiere: str = "GI-ILSI",
    encadrant: str = "",
    company: Optional[str] = None,
    metadata_mode: str = "auto",
    uploaded_by: Optional[int] = None,
    doc_status: str = "waiting",
) -> dict:
    """Validate, deduplicate and create the document row + PDF file."""
    validated = validate_pdf_bytes(data, filename, cfg)
    metadata_mode = normalize_metadata_mode(metadata_mode)

    if filiere not in FILIERES:
        raise IngestionError(f"Invalid filiere: {filiere}")
    if year is None:
        year = datetime.now(timezone.utc).year

    with connection(cfg) as conn:
        duplicate = get_document_by_sha(conn, validated.sha256)
        if duplicate is not None:
            raise DuplicateDocumentError(duplicate["id"], duplicate["name"])

        file_path = store_pdf(validated.sha256, data, cfg)[0]

        try:
            row = conn.execute(
                """
                INSERT INTO documents
                    (name, filiere, encadrant, author, year, company, status,
                     metadata_mode, uploaded_by, file_path, file_name, file_size,
                     sha256)
                VALUES (%s, %s::filiere_enum, %s, %s, %s, %s,
                        %s::document_status, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    name or Path(filename).stem or "Untitled",
                    filiere,
                    encadrant,
                    author,
                    year,
                    company,
                    doc_status,
                    metadata_mode,
                    uploaded_by,
                    file_path,
                    Path(filename).name,
                    validated.size,
                    validated.sha256,
                ),
            ).fetchone()
        except psycopg.errors.UniqueViolation:
            conn.rollback()
            existing = get_document_by_sha(conn, validated.sha256)
            if existing is not None:
                raise DuplicateDocumentError(existing["id"], existing["name"])
            raise

    return row


def delete_document(document_id: int, cfg: Settings = settings) -> None:
    """Delete vectors, the PostgreSQL row and the stored PDF."""
    with connection(cfg) as conn:
        document = get_document(conn, document_id)
    if document is None:
        raise IngestionError(f"Document #{document_id} not found.")

    get_retrieval_index(cfg).delete_document(document_id)

    with connection(cfg) as conn:
        delete_document_row(conn, document_id)

    delete_stored_pdf(document.get("file_path"), cfg)


def update_document_metadata(
    document_id: int,
    fields: dict[str, Any],
    cfg: Settings = settings,
) -> dict:
    """Update the document row.

    Retrieval reads metadata from ``documents`` at query time, so there is no
    copy stored on the chunks to keep in sync.
    """
    allowed = {
        "name",
        "author",
        "year",
        "filiere",
        "encadrant",
        "company",
        "keywords",
        "validated",
        "metadata_mode",
    }
    cleaned = {key: value for key, value in fields.items() if key in allowed}
    if isinstance(cleaned.get("keywords"), list):
        cleaned["keywords"] = ", ".join(cleaned["keywords"])

    with connection(cfg) as conn:
        update_document(conn, document_id, cleaned)
        document = get_document(conn, document_id)
    if document is None:
        raise IngestionError(f"Document #{document_id} not found.")

    return document
