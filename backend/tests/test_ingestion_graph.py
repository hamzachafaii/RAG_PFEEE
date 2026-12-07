"""Graph tests use an in-memory chunk store, so they need no database.

The real pgvector store is exercised by ``tests/test_pgvector_store.py``.
"""

from pathlib import Path

import fitz  # PyMuPDF, used only to build test PDFs
from PIL import Image, ImageDraw, ImageFont
from langchain_core.runnables import RunnableLambda

from app.rag.graph import build_graph, clean_text

FAKE_META = {
    "title": "Detection de defauts",
    "author": "A. Eleve",
    "year": 2024,
    "filiere": "GM",
    "encadrant": "Pr. Hosni",
    "keywords": ["vision", "yolo"],
}
calls = {"meta": 0}


class MemoryChunkStore:
    """Minimal duck-typed store matching ``PgVectorIndex``'s graph contract."""

    def __init__(self):
        self.rows: dict[str, dict] = {}

    def has_sha256(self, digest):
        return any(row["sha256"] == digest for row in self.rows.values())

    def delete_document(self, document_id):
        stale = [
            key
            for key, row in self.rows.items()
            if row["document_id"] == int(document_id)
        ]
        for key in stale:
            del self.rows[key]
        return len(stale)

    def add_chunks(self, chunks, *, ids, document_id, sha256):
        self.delete_document(document_id)
        for chunk, chunk_id in zip(chunks, ids):
            self.rows[chunk_id] = {
                "id": chunk_id,
                "document_id": int(document_id),
                "page": int((chunk.metadata or {}).get("page") or 0),
                "content": chunk.page_content,
                "sha256": sha256,
            }
        return len(chunks)

    def for_document(self, document_id):
        return [
            row
            for row in self.rows.values()
            if row["document_id"] == int(document_id)
        ]


def fake_metadata_chain():
    def _f(prompt):
        calls["meta"] += 1
        return dict(FAKE_META)

    return RunnableLambda(_f)


def make_native_pdf(path):
    doc = fitz.open()
    for i in range(3):
        page = doc.new_page()
        text = f"Chapitre {i + 1}. " + (
            "Le systeme de vision detecte les defauts de surface. " * 25
        )
        page.insert_textbox(fitz.Rect(40, 40, 550, 800), text, fontsize=11)
    doc.save(path)


def make_scanned_pdf(path):
    img = Image.new("RGB", (1240, 700), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44
        )
    except OSError:
        font = ImageFont.load_default()
    d.text((60, 100), "Rapport de PFE ENSAM Meknes", fill="black", font=font)
    d.text((60, 200), "Detection de defauts par vision", fill="black", font=font)
    # Keep the intermediate image next to the test PDF (tmp_path), not /tmp,
    # which does not exist on Windows.
    scan_png = str(Path(path).with_suffix(".png"))
    img.save(scan_png)
    doc = fitz.open()
    page = doc.new_page(width=620, height=350)
    page.insert_image(page.rect, filename=scan_png)
    doc.save(path)


def new_graph():
    store = MemoryChunkStore()
    return build_graph(fake_metadata_chain(), store), store


def run(graph, path, doc_id):
    return graph.invoke(
        {"path": path, "document_id": doc_id},
        config={"configurable": {"thread_id": str(doc_id)}},
    )


def test_native_pdf_is_indexed(tmp_path):
    p = str(tmp_path / "native.pdf")
    make_native_pdf(p)
    graph, store = new_graph()
    out = run(graph, p, 1)
    assert out["n_chunks"] > 0 and not out["duplicate"]
    rows = store.for_document(1)
    assert len(rows) == out["n_chunks"]
    assert rows[0]["page"] >= 1
    assert rows[0]["id"].startswith("1:c:")


def test_manual_mode_never_calls_llm(tmp_path):
    p = str(tmp_path / "native.pdf")
    make_native_pdf(p)
    calls["meta"] = 0
    graph, store = new_graph()
    out = graph.invoke(
        {
            "path": p,
            "document_id": 9,
            "metadata_mode": "manual",
        },
        config={"configurable": {"thread_id": "9"}},
    )

    assert calls["meta"] == 0
    assert out["n_chunks"] > 0
    assert not out.get("metadata")
    assert len(store.for_document(9)) == out["n_chunks"]


def test_duplicate_stops_early(tmp_path):
    p = str(tmp_path / "native.pdf")
    make_native_pdf(p)
    graph, store = new_graph()
    run(graph, p, 1)
    n_before = len(store.rows)
    calls["meta"] = 0
    out = run(graph, p, 2)
    assert out["duplicate"] is True and "n_chunks" not in out
    assert calls["meta"] == 0
    assert len(store.rows) == n_before


def test_reingestion_gives_same_ids(tmp_path):
    p = str(tmp_path / "native.pdf")
    make_native_pdf(p)
    graph, store = new_graph()
    run(graph, p, 1)
    ids_first = sorted(row["id"] for row in store.for_document(1))
    store.delete_document(1)
    run(graph, p, 1)
    ids_second = sorted(row["id"] for row in store.for_document(1))
    assert ids_first == ids_second and len(ids_first) > 0


def test_scanned_pdf_goes_through_real_ocr(tmp_path):
    p = str(tmp_path / "scan.pdf")
    make_scanned_pdf(p)
    graph, store = new_graph()
    visited = []
    for ev in graph.stream(
        {"path": p, "document_id": 3},
        config={"configurable": {"thread_id": "3"}},
        stream_mode="updates",
    ):
        visited += list(ev.keys())
    assert "load_ocr" in visited
    text = " ".join(row["content"] for row in store.for_document(3)).lower()
    assert "pfe" in text or "rapport" in text


def test_clean_text_removes_nul_bytes():
    assert clean_text("a\x00b\x00") == "a b "
    assert clean_text(None) == ""
    assert clean_text("plain text") == "plain text"


def test_graph_diagram():
    graph, _ = new_graph()
    mermaid = graph.get_graph().draw_mermaid()
    assert "load_ocr" in mermaid and "hash_file" in mermaid
