"""Embedding providers used by the RAG ingestion and retrieval paths.

The pipeline never creates vectors implicitly: every pgvector write and query
receives explicit embeddings produced by one of the providers below. The
providers stay behind a tiny protocol so tests can run with a deterministic
fake.
"""

from __future__ import annotations

import hashlib
import math
import re
import time
from typing import Protocol, runtime_checkable

from ..config import Settings, settings

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Minimal contract shared by all embedding implementations."""

    name: str

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return one dense vector per input text, in the same order."""
        ...


def _stable_hash(token: str, salt: str) -> int:
    """Return a process-stable 64 bit hash (Python's ``hash`` is randomized)."""
    digest = hashlib.blake2b(
        f"{salt}:{token}".encode("utf-8"), digest_size=8
    ).digest()
    return int.from_bytes(digest, "big")


class FakeEmbeddings:
    """Deterministic hashing embeddings for tests and offline development."""

    def __init__(self, dim: int = 64) -> None:
        if dim <= 0:
            raise ValueError("FakeEmbeddings dimension must be positive")
        self.dim = int(dim)
        self.name = f"fake-{self.dim}"

    def _encode_one(self, text: str) -> list[float]:
        normalized = (text or "").lower()
        tokens = _TOKEN_RE.findall(normalized)
        trigrams = [
            normalized[i : i + 3] for i in range(max(0, len(normalized) - 2))
        ]
        features = tokens + trigrams or ["<empty>"]

        vector = [0.0] * self.dim
        for feature in features:
            raw = _stable_hash(feature, "feature")
            index = raw % self.dim
            sign = 1.0 if (raw >> 63) & 1 else -1.0
            vector[index] += sign

        raw = _stable_hash(normalized, "text")
        vector[raw % self.dim] += 2.0 * (1.0 if (raw >> 63) & 1 else -1.0)

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(text) for text in texts]


class SentenceTransformerEmbeddings:
    """Sentence-transformers backend with lazy model loading."""

    def __init__(
        self,
        model_name: str,
        device: str = "cpu",
        batch_size: int = 32,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.batch_size = max(1, int(batch_size))
        self.name = model_name
        self._model = None

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                "sentence-transformers is not installed or could not be "
                f"imported; cannot load embedding model {self.model_name!r}: "
                f"{exc}"
            ) from exc

        try:
            self._model = SentenceTransformer(self.model_name, device=self.device)
        except Exception as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                f"Failed to load embedding model {self.model_name!r} on "
                f"device {self.device!r}: {exc}"
            ) from exc
        return self._model

    def encode(self, texts: list[str]) -> list[list[float]]:
        texts = list(texts)
        if not texts:
            return []
        model = self._load()
        try:
            vectors = model.encode(
                texts,
                batch_size=self.batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        except Exception as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                f"Failed to encode texts with embedding model "
                f"{self.model_name!r}: {exc}"
            ) from exc
        return [[float(value) for value in row] for row in vectors]


class OpenRouterEmbeddings:
    """Embeddings served by an OpenAI-compatible API (OpenRouter).

    Qwen3-Embedding is instruction-aware: queries are prefixed with a short
    task instruction while documents are embedded as-is. ``dimensions`` uses
    the model's MRL truncation, which keeps vectors indexable by pgvector
    (HNSW supports up to 2,000 dimensions for ``vector``).
    """

    def __init__(self, cfg: Settings = settings) -> None:
        from openai import OpenAI

        from .llm import _system_trust_http_client

        if not cfg.embedding_api_key:
            raise RuntimeError(
                "No API key configured for OpenRouter embeddings; set "
                "EMBEDDING_API_KEY or OPENROUTER_API_KEY."
            )
        self.name = cfg.embedding_model
        self._model = cfg.embedding_model
        self._dimensions = int(cfg.embedding_dimensions or 0)
        self._batch_size = max(1, int(cfg.embedding_batch_size or 32))
        self._client = OpenAI(
            api_key=cfg.embedding_api_key,
            base_url=cfg.embedding_base_url,
            http_client=_system_trust_http_client(),
        )

    @staticmethod
    def _query_text(text: str) -> str:
        return (
            "Instruct: Retrieve the passages that answer the query.\n"
            f"Query: {text}"
        )

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            kwargs = {"model": self._model, "input": batch}
            if self._dimensions:
                kwargs["dimensions"] = self._dimensions

            last_error: Exception | None = None
            for attempt in range(3):
                try:
                    response = self._client.embeddings.create(**kwargs)
                    break
                except Exception as exc:  # pragma: no cover - network dependent
                    last_error = exc
                    if attempt == 2:
                        raise RuntimeError(
                            f"Embedding request failed: {exc}"
                        ) from exc
                    time.sleep(2**attempt)
            else:  # pragma: no cover - defensive
                raise RuntimeError(f"Embedding request failed: {last_error}")

            items = sorted(response.data, key=lambda item: item.index)
            for item in items:
                vector = [float(value) for value in item.embedding]
                if self._dimensions and len(vector) != self._dimensions:
                    raise RuntimeError(
                        "Embedding dimension mismatch: expected "
                        f"{self._dimensions}, got {len(vector)}"
                    )
                vectors.append(vector)
        return vectors

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Embed documents (no instruction prefix)."""
        texts = list(texts)
        if not texts:
            return []
        return self._embed(texts)

    def encode_query(self, texts: list[str]) -> list[list[float]]:
        """Embed search queries with Qwen's retrieval instruction prefix."""
        texts = list(texts)
        if not texts:
            return []
        return self._embed([self._query_text(text) for text in texts])


def get_embeddings(cfg: Settings = settings) -> EmbeddingProvider:
    """Build the provider selected by ``cfg.embedding_provider``."""
    provider = (cfg.embedding_provider or "").strip().lower()
    if provider in {"fake", "hash", "hashing", "test"}:
        return FakeEmbeddings()
    if provider in {"openrouter", "qwen"}:
        return OpenRouterEmbeddings(cfg)
    return SentenceTransformerEmbeddings(
        model_name=cfg.embedding_model,
        device=cfg.embedding_device,
        batch_size=cfg.embedding_batch_size,
    )
