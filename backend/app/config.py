"""Application settings loaded from environment variables / backend/.env."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _origins(name: str, default: str) -> tuple[str, ...]:
    raw = os.getenv(name, default)
    return tuple(part.strip() for part in raw.split(",") if part.strip())


_PEM_CERT_RE = re.compile(
    r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.DOTALL
)


def _windows_ca_bundle(data_dir: Path) -> Path | None:
    """Merge certifi, any existing CA bundle and the Windows store.

    On machines where TLS is intercepted (antivirus web shield, corporate
    proxy), the intercepting root is trusted by the OS store but absent from
    certifi, so ``requests`` / huggingface downloads fail certificate
    verification. The merged bundle makes both work. Windows only; returns
    ``None`` elsewhere. Delete ``data/ca-bundle.pem`` to force a rebuild.
    """
    if os.name != "nt":
        return None
    try:
        import ssl

        import certifi
    except Exception:  # pragma: no cover - dependency/env dependent
        return None

    target = data_dir / "ca-bundle.pem"
    if target.exists() and target.stat().st_size > 0:
        return target

    try:
        sources = [
            Path(certifi.where()).read_text(encoding="utf-8", errors="ignore")
        ]
        # Keep whatever the environment already trusts (e.g. conda's bundle).
        existing = os.environ.get("SSL_CERT_FILE")
        if existing and Path(existing).is_file():
            sources.append(
                Path(existing).read_text(encoding="utf-8", errors="ignore")
            )
        for store in ("ROOT", "CA"):
            try:
                certificates = ssl.enum_certificates(store)
            except Exception:  # pragma: no cover - store may be unavailable
                continue
            for der, encoding, _trust in certificates:
                if encoding == "x509_asn":
                    sources.append(ssl.DER_cert_to_PEM_cert(der))

        seen: set[str] = set()
        blocks: list[str] = []
        for source in sources:
            for block in _PEM_CERT_RE.findall(source):
                if block not in seen:
                    seen.add(block)
                    blocks.append(block)

        data_dir.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(blocks) + "\n", encoding="ascii", errors="ignore")
        return target
    except Exception:  # pragma: no cover - defensive
        return None


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret_key: str
    access_token_expire_minutes: int
    cors_origins: tuple[str, ...]

    pdf_dir: Path
    data_dir: Path
    max_upload_mb: int

    embedding_provider: str
    embedding_model: str
    embedding_device: str
    embedding_batch_size: int
    embedding_dimensions: int
    embedding_api_key: str
    embedding_base_url: str

    llm_provider: str
    llm_model: str
    llm_api_key: str
    llm_base_url: str

    # Decision layer: Jev (OpenRouter Decisions API) answers typed questions
    # for routing and relevance grading. Optional and fail-open.
    decision_enabled: bool
    decision_model: str
    decision_api_key: str
    decision_base_url: str
    decision_timeout: float
    decision_threshold: float

    # Query rewriting needs a text model because Jev only returns decisions.
    rewrite_enabled: bool
    rewrite_model: str

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(_env("DATA_DIR", str(BACKEND_DIR / "data"))).resolve()

        # Must happen before requests / huggingface_hub make any HTTPS call.
        bundle = _windows_ca_bundle(data_dir)
        if bundle is not None:
            # httpx/httpcore and huggingface_hub read SSL_CERT_FILE; requests
            # and curl use their own variables.
            os.environ["SSL_CERT_FILE"] = str(bundle)
            os.environ.setdefault("REQUESTS_CA_BUNDLE", str(bundle))
            os.environ.setdefault("CURL_CA_BUNDLE", str(bundle))

        openrouter_key = (
            os.getenv("OPENROUTER_API_KEY")
            or os.environ.get("OPENROUTER-API-KEY-QWEN", "")
        )
        deepseek_key = (
            os.getenv("DEEPSEEK_API_KEY")
            or os.environ.get("DEEPSEEK-API-KEY", "")
        )

        provider = _env("LLM_PROVIDER", "auto").lower()
        if provider == "auto":
            if openrouter_key:
                provider = "openrouter"
            elif deepseek_key:
                provider = "deepseek"
            else:
                provider = "fake"

        # Provider-specific defaults; every value stays overridable from .env.
        if provider == "openrouter":
            api_key = openrouter_key or os.getenv("LLM_API_KEY", "")
            default_model = "qwen/qwen4-35b-a3b"
            default_base_url = "https://openrouter.ai/api/v1"
        elif provider == "deepseek":
            api_key = deepseek_key or os.getenv("LLM_API_KEY", "")
            default_model = "deepseek-chat"
            default_base_url = "https://api.deepseek.com"
        else:
            api_key = (
                os.getenv("LLM_API_KEY", "") or openrouter_key or deepseek_key
            )
            default_model = "qwen/qwen4-35b-a3b"
            default_base_url = "https://openrouter.ai/api/v1"

        # Embeddings: local sentence-transformers or an OpenAI-compatible API.
        embedding_provider = _env("EMBEDDING_PROVIDER", "sentence").lower()
        if embedding_provider in {"openrouter", "qwen"}:
            default_embedding_model = "qwen/qwen3-embedding-8b"
            default_embedding_dimensions = 1024
            embedding_api_key = (
                os.getenv("EMBEDDING_API_KEY")
                or openrouter_key
                or os.getenv("LLM_API_KEY", "")
            )
            embedding_base_url = _env(
                "EMBEDDING_BASE_URL", "https://openrouter.ai/api/v1"
            )
        else:
            default_embedding_model = (
                "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
            )
            default_embedding_dimensions = 384
            embedding_api_key = os.getenv("EMBEDDING_API_KEY", "")
            embedding_base_url = _env("EMBEDDING_BASE_URL", "")

        # Decision layer. Jev is served only by OpenRouter, so it never falls
        # back to a DeepSeek key. "auto" enables it as soon as a key is found;
        # a missing key simply means /chat keeps the non-decision baseline.
        decision_model = _env("DECISION_MODEL", "typesafe/jev-1.14")
        decision_api_key = os.getenv("DECISION_API_KEY", "") or openrouter_key
        decision_flag = _env("DECISION_ENABLED", "auto").strip().lower()
        if decision_flag == "auto":
            decision_enabled = bool(decision_api_key and decision_model)
        else:
            decision_enabled = decision_flag not in {"0", "false", "no", "off"}

        # Rewriting is text generation, which Jev cannot do, so it stays on a
        # regular chat model. Defaults to the main model until REWRITE_MODEL is
        # set to something smaller and faster.
        rewrite_model = _env("REWRITE_MODEL", default_model)
        rewrite_flag = _env("REWRITE_ENABLED", "auto").strip().lower()
        if rewrite_flag == "auto":
            rewrite_enabled = bool(api_key) and provider != "fake"
        else:
            rewrite_enabled = rewrite_flag not in {"0", "false", "no", "off"}

        return cls(
            database_url=_env(
                "DATABASE_URL",
                "postgresql://postgres:123@127.0.0.1:5432/rag_db",
            ),
            jwt_secret_key=_env("JWT_SECRET_KEY", "dev-only-change-me"),
            access_token_expire_minutes=_env_int(
                "ACCESS_TOKEN_EXPIRE_MINUTES", 60 * 24
            ),
            cors_origins=_origins(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173",
            ),
            pdf_dir=Path(_env("PDF_DIR", str(PROJECT_DIR / "pdf"))).resolve(),
            data_dir=data_dir,
            max_upload_mb=_env_int("MAX_UPLOAD_MB", 50),
            embedding_provider=embedding_provider,
            embedding_model=_env("EMBEDDING_MODEL", default_embedding_model),
            embedding_device=_env("EMBEDDING_DEVICE", "cpu"),
            embedding_batch_size=_env_int("EMBEDDING_BATCH_SIZE", 32),
            embedding_dimensions=_env_int(
                "EMBEDDING_DIMENSIONS", default_embedding_dimensions
            ),
            embedding_api_key=embedding_api_key,
            embedding_base_url=embedding_base_url,
            llm_provider=provider,
            llm_model=_env("LLM_MODEL", default_model),
            llm_api_key=api_key,
            llm_base_url=_env("LLM_BASE_URL", default_base_url),
            decision_enabled=decision_enabled,
            decision_model=decision_model,
            decision_api_key=decision_api_key,
            decision_base_url=_env(
                "DECISION_BASE_URL", "https://openrouter.ai/api/alpha/decisions"
            ),
            decision_timeout=_env_float("DECISION_TIMEOUT", 3.0),
            decision_threshold=_env_float("DECISION_THRESHOLD", 0.5),
            rewrite_enabled=rewrite_enabled,
            rewrite_model=rewrite_model,
        )

    def ensure_directories(self) -> None:
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)


settings = Settings.from_env()
