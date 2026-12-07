"""PostgreSQL helpers shared by the ingestion pipeline."""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterator, Optional

import psycopg
from psycopg.rows import dict_row

from .config import Settings, settings

DOCUMENT_FIELDS = {
    "name",
    "filiere",
    "encadrant",
    "author",
    "year",
    "company",
    "status",
    "status_detail",
    "keywords",
    "validated",
    "metadata_mode",
    "file_path",
    "file_name",
    "file_size",
    "sha256",
}


@contextmanager
def connection(cfg: Settings = settings) -> Iterator[psycopg.Connection]:
    with psycopg.connect(cfg.database_url, row_factory=dict_row) as conn:
        yield conn


def get_document(conn: psycopg.Connection, document_id: int) -> Optional[dict]:
    return conn.execute(
        "SELECT * FROM documents WHERE id = %s", (document_id,)
    ).fetchone()


def get_document_by_sha(
    conn: psycopg.Connection, digest: str
) -> Optional[dict]:
    return conn.execute(
        "SELECT id, name FROM documents WHERE sha256 = %s", (digest,)
    ).fetchone()


def set_status(
    conn: psycopg.Connection,
    document_id: int,
    status: str,
    detail: Optional[dict[str, Any]] = None,
) -> None:
    if detail is None:
        conn.execute(
            "UPDATE documents SET status = %s::document_status WHERE id = %s",
            (status, document_id),
        )
    else:
        conn.execute(
            """
            UPDATE documents
            SET status = %s::document_status,
                status_detail = %s::jsonb
            WHERE id = %s
            """,
            (status, json.dumps(detail, ensure_ascii=False), document_id),
        )


def update_document(
    conn: psycopg.Connection,
    document_id: int,
    fields: dict[str, Any],
) -> None:
    updates: list[str] = []
    values: list[Any] = []

    for field, value in fields.items():
        if field not in DOCUMENT_FIELDS:
            continue
        # PostgreSQL text cannot contain NUL bytes.
        if isinstance(value, str):
            value = value.replace("\x00", " ")
        if field == "filiere":
            updates.append("filiere = %s::filiere_enum")
            values.append(value)
        elif field == "status":
            updates.append("status = %s::document_status")
            values.append(value)
        elif field == "status_detail":
            updates.append("status_detail = %s::jsonb")
            values.append(json.dumps(value, ensure_ascii=False))
        else:
            updates.append(f"{field} = %s")
            values.append(value)

    if not updates:
        return

    values.append(document_id)
    conn.execute(
        f"UPDATE documents SET {', '.join(updates)} WHERE id = %s",
        tuple(values),
    )


def delete_document_row(conn: psycopg.Connection, document_id: int) -> None:
    conn.execute("DELETE FROM documents WHERE id = %s", (document_id,))
