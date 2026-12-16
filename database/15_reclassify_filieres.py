"""Reclassify ``documents.filiere`` without re-embedding anything.

The filière is a column on ``documents``; it is joined at query time and is
not part of ``chunks.embedding``. This script therefore only updates that
column -- no chunk, vector or PDF is rewritten.

Read-only by default. Pass ``--apply`` to write, which first saves a JSON
backup of the old values.

Examples:
    python database/15_reclassify_filieres.py --limit 10
    python database/15_reclassify_filieres.py --only-default --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.config import settings  # noqa: E402
from backend.app.db import connection  # noqa: E402
from backend.app.rag.decision import JevDecisionClient  # noqa: E402


def safe(text: str, limit: int = 70) -> str:
    return (text or "")[:limit].encode("ascii", "backslashreplace").decode()


def pdf_text(path: Path, pages: int) -> str:
    try:
        import fitz

        with fitz.open(path) as pdf:
            text = "\n".join(
                pdf[index].get_text("text")
                for index in range(min(pages, len(pdf)))
            )
        return text[:12000]
    except Exception:
        return ""


def chunk_text(conn, document_id: int) -> str:
    rows = conn.execute(
        """
        SELECT content FROM chunks
        WHERE document_id = %s AND page <= 2
        ORDER BY page, id
        LIMIT 3
        """,
        (document_id,),
    ).fetchall()
    return "\n".join(row["content"] for row in rows)[:12000]


def document_text(conn, doc: dict, pages: int) -> str:
    candidates: list[Path] = []
    if doc.get("sha256"):
        candidates.append(settings.pdf_dir / f"{doc['sha256']}.pdf")
    if doc.get("file_path"):
        path = Path(doc["file_path"])
        candidates.append(path if path.is_absolute() else ROOT / path)

    for path in candidates:
        if path.is_file():
            text = pdf_text(path, pages)
            if text.strip():
                return text
    return chunk_text(conn, doc["id"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write changes")
    parser.add_argument("--limit", type=int, default=0, help="inspect N rows")
    parser.add_argument(
        "--only-default",
        action="store_true",
        help="only rows currently set to GI-ILSI",
    )
    parser.add_argument(
        "--include-manual",
        action="store_true",
        help="also reclassify metadata_mode='manual' rows",
    )
    parser.add_argument("--pages", type=int, default=2, help="PDF pages to read")
    parser.add_argument(
        "--doc-ids",
        default="",
        help="comma-separated document ids (default: all)",
    )
    args = parser.parse_args()

    client = JevDecisionClient(settings)
    if not client.enabled:
        print("warning: decision model disabled; only cover-page declarations apply")

    settings.ensure_directories()

    with connection(settings) as conn:
        if args.apply:
            labels = {
                row["enumlabel"]
                for row in conn.execute(
                    """
                    SELECT enumlabel FROM pg_enum e
                    JOIN pg_type t ON t.oid = e.enumtypid
                    WHERE t.typname = 'filiere_enum'
                    """
                ).fetchall()
            }
            if "UNKNOWN" not in labels:
                print(
                    "error: UNKNOWN is missing from filiere_enum. Run "
                    "database/14_unknown_filiere.sql first."
                )
                return 1

        clauses: list[str] = []
        params: list = []
        if args.doc_ids:
            ids = [
                int(part) for part in args.doc_ids.split(",") if part.strip()
            ]
            clauses.append("id = ANY(%s)")
            params.append(ids)
        if args.only_default:
            clauses.append("filiere::text = 'GI-ILSI'")
        if not args.include_manual:
            clauses.append("metadata_mode = 'auto'")
        sql = (
            "SELECT id, name, filiere::text AS filiere, metadata_mode, "
            "file_path, sha256 FROM documents"
        )
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id"
        if args.limit:
            sql += " LIMIT %s"
            params.append(args.limit)

        docs = conn.execute(sql, tuple(params)).fetchall()
        print(f"{len(docs)} document(s); apply={args.apply}")

        changes: list[tuple[dict, str, float]] = []
        for doc in docs:
            # Title-only rows (seed data, missing PDF) can still be classified.
            text = document_text(conn, doc, args.pages) or (doc.get("name") or "")
            if not text.strip():
                print(f"{doc['id']:5d} skip (no text)  {safe(doc['name'])}")
                continue

            decision = client.classify_filiere(text)
            new = decision.filiere
            old = doc["filiere"] or "-"
            marker = "*" if new != old else " "
            print(
                f"{doc['id']:5d} {old:9s} -> {new:9s} "
                f"conf={decision.confidence:.2f} {marker} {safe(doc['name'])}"
            )
            if new != old:
                changes.append((doc, new, decision.confidence))

        print(f"\n{len(changes)} change(s)")

        if args.apply and changes:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup = settings.data_dir / "reclassify" / f"filiere_{stamp}.json"
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_text(
                json.dumps(
                    [
                        {
                            "id": doc["id"],
                            "name": doc["name"],
                            "old": doc["filiere"],
                            "new": new,
                            "confidence": confidence,
                        }
                        for doc, new, confidence in changes
                    ],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            for doc, new, _confidence in changes:
                conn.execute(
                    "UPDATE documents SET filiere = %s::filiere_enum WHERE id = %s",
                    (new, doc["id"]),
                )
            conn.commit()
            print(f"applied {len(changes)} update(s); backup: {backup}")

        counts = conn.execute(
            """
            SELECT filiere::text AS filiere, count(*) AS n
            FROM documents GROUP BY filiere ORDER BY n DESC
            """
        ).fetchall()
        print("\ncurrent distribution:")
        for row in counts:
            print(f"  {row['filiere']:9s} {row['n']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
