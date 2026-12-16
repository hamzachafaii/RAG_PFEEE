"""LLM providers used by the RAG chat and the ingestion graph."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional, Protocol

from ..config import Settings, settings

logger = logging.getLogger(__name__)


class LLMProvider(Protocol):
    """Minimal chat contract shared by the providers."""

    name: str

    def chat(self, messages: list[dict[str, str]]) -> str:
        ...

    def stream(self, messages: list[dict[str, str]]):
        """Yield answer deltas in order."""
        ...


def _system_trust_http_client(timeout: float = 120.0):
    """Return an HTTP client that trusts the operating system certificate store.

    ``httpcore`` prefers ``SSL_CERT_FILE`` when it is set, which breaks on
    machines where TLS is intercepted (antivirus web shield, corporate proxy):
    the intercepting root lives in the OS store, not in that CA bundle. The
    context built here uses the OS store, so both plain and intercepted
    connections verify. Returns ``None`` when the OpenAI SDK's HTTP library
    cannot be found.
    """
    import ssl
    import sys

    import openai  # noqa: F401  (ensures the SDK's httpx module is imported)

    httpx_module = sys.modules.get("httpx2") or sys.modules.get("httpx")
    if httpx_module is None:
        return None
    try:
        context = ssl.create_default_context()
        return httpx_module.Client(verify=context, timeout=timeout)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Could not build an OS-trust HTTP client: %s", exc)
        return None


class FakeLLM:
    """Deterministic provider used by tests and as an offline fallback."""

    name = "fake"

    def chat(self, messages: list[dict[str, str]]) -> str:
        return "Fake LLM answer based on the retrieved context. Sources: [1]."

    def stream(self, messages: list[dict[str, str]]):
        text = self.chat(messages)
        for start in range(0, len(text), 24):
            yield text[start : start + 24]


class OpenAICompatibleLLM:
    """OpenAI-compatible chat client (DeepSeek, OpenRouter, ...)."""

    def __init__(self, cfg: Settings, model: Optional[str] = None) -> None:
        from openai import OpenAI

        self.name = cfg.llm_provider
        headers = None
        if cfg.llm_provider == "openrouter":
            # Optional attribution headers recommended by OpenRouter.
            headers = {
                "HTTP-Referer": "http://localhost:8000",
                "X-Title": "University RAG",
            }
        self._client = OpenAI(
            api_key=cfg.llm_api_key,
            base_url=cfg.llm_base_url,
            default_headers=headers,
            http_client=_system_trust_http_client(),
        )
        self._model = model or cfg.llm_model

    def _request(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: Optional[int] = None,
    ) -> str:
        attempts = 3
        for attempt in range(attempts):
            try:
                kwargs = {
                    "model": self._model,
                    "messages": messages,
                    "temperature": temperature,
                }
                if max_tokens is not None:
                    kwargs["max_tokens"] = max_tokens
                response = self._client.chat.completions.create(**kwargs)
                return (response.choices[0].message.content or "").strip()
            except Exception as exc:  # pragma: no cover - network dependent
                status = getattr(exc, "status_code", None)
                transient = (
                    status in {429, 500, 502, 503, 504}
                    or type(exc).__name__
                    in {
                        "APITimeoutError",
                        "APIConnectionError",
                        "RateLimitError",
                        "InternalServerError",
                    }
                )
                if transient and attempt < attempts - 1:
                    delay = 2**attempt
                    logger.warning(
                        "Transient LLM error (%s), retrying in %ss", exc, delay
                    )
                    time.sleep(delay)
                    continue
                logger.warning("LLM call failed: %s", exc)
                return ""
        return ""

    def chat(self, messages: list[dict[str, str]]) -> str:
        return self._request(messages, temperature=0.2, max_tokens=1024)

    def stream(self, messages: list[dict[str, str]]):
        """Yield answer deltas from the OpenAI-compatible streaming API.

        No automatic retry: once tokens have been sent, a second attempt would
        duplicate text. ``POST /chat/stream`` turns an exception into an
        interruption message instead.
        """
        kwargs = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 1024,
            "stream": True,
        }
        response = self._client.chat.completions.create(**kwargs)
        for chunk in response:
            choices = getattr(chunk, "choices", None) or []
            if not choices:
                continue
            delta = getattr(choices[0].delta, "content", None)
            if delta:
                yield delta


def get_llm(cfg: Settings = settings) -> LLMProvider:
    provider = cfg.llm_provider.lower()
    if provider in {"deepseek", "openrouter"} and cfg.llm_api_key:
        try:
            return OpenAICompatibleLLM(cfg)
        except Exception as exc:  # pragma: no cover - optional dependency
            logger.warning("%s provider unavailable: %s", provider, exc)
    if provider != "fake":
        logger.warning("Using FakeLLM (provider=%s)", provider)
    return FakeLLM()


def get_langchain_chat_model(cfg: Settings = settings):
    """Return the configured LLM as a LangChain chat model.

    Used by the ingestion graph for structured metadata extraction. Both
    DeepSeek and OpenRouter expose OpenAI-compatible endpoints, so
    ``ChatOpenAI`` is enough.
    """
    if not cfg.llm_api_key:
        raise RuntimeError(
            "No LLM API key configured; set OPENROUTER_API_KEY, "
            "DEEPSEEK_API_KEY or LLM_API_KEY."
        )
    from langchain_openai import ChatOpenAI

    kwargs = {
        "model": cfg.llm_model,
        "api_key": cfg.llm_api_key,
        "base_url": cfg.llm_base_url,
        "temperature": 0.0,
        "max_retries": 2,
    }
    http_client = _system_trust_http_client()
    if http_client is not None:
        kwargs["http_client"] = http_client

    return ChatOpenAI(**kwargs)


_chat_llm: Optional[LLMProvider] = None
_chat_llm_lock = threading.Lock()


def get_chat_llm(cfg: Settings = settings) -> LLMProvider:
    """Process-wide cached provider used by ``POST /chat``."""
    global _chat_llm
    if _chat_llm is None:
        with _chat_llm_lock:
            if _chat_llm is None:
                _chat_llm = get_llm(cfg)
    return _chat_llm


_rewrite_llm: Optional[LLMProvider] = None
_rewrite_llm_lock = threading.Lock()


def get_rewrite_llm(cfg: Settings = settings) -> LLMProvider:
    """Small text model used to rewrite follow-up questions.

    Jev answers typed decisions only, so rewriting (which must emit a query
    string) stays on an OpenAI-compatible chat model. Cached separately from
    ``get_chat_llm`` because it is usually a different, cheaper model.
    """
    global _rewrite_llm
    if _rewrite_llm is None:
        with _rewrite_llm_lock:
            if _rewrite_llm is None:
                provider = cfg.llm_provider.lower()
                if (
                    cfg.rewrite_enabled
                    and provider in {"deepseek", "openrouter"}
                    and cfg.llm_api_key
                ):
                    try:
                        _rewrite_llm = OpenAICompatibleLLM(
                            cfg, model=cfg.rewrite_model
                        )
                    except Exception as exc:  # pragma: no cover - optional dep
                        logger.warning("rewrite provider unavailable: %s", exc)
                if _rewrite_llm is None:
                    _rewrite_llm = FakeLLM()
    return _rewrite_llm
