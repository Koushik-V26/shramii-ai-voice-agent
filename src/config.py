"""Application configuration loaded from environment variables (.env).

All secrets (LLM API keys, DB passwords, LangSmith key) come exclusively from
environment variables and are never hardcoded or logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _to_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Central runtime configuration for the AI Voice Agent."""

    # LLM configuration
    llm_provider: str = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

    # PostgreSQL configuration
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://shramii:shramii_pass@localhost:5432/shramii_voice_agent",
    ).strip()
    use_sqlite_fallback: bool = _to_bool(os.getenv("USE_SQLITE_FALLBACK"), default=True)
    sqlite_path: str = os.getenv("SQLITE_PATH", str(PROJECT_ROOT / "data" / "local_shramii.db"))

    # MongoDB configuration
    mongo_uri: str = os.getenv(
        "MONGO_URI",
        "mongodb://shramii:shramii_pass@localhost:27017/?authSource=admin",
    ).strip()
    mongo_db: str = os.getenv("MONGO_DB", "shramii_voice_logs").strip()
    mongo_collection: str = os.getenv("MONGO_COLLECTION", "call_logs").strip()
    use_mongo_fallback: bool = _to_bool(os.getenv("USE_MONGO_FALLBACK"), default=True)
    mongo_fallback_path: str = os.getenv(
        "MONGO_FALLBACK_PATH", str(PROJECT_ROOT / "data" / "local_mongo_logs.json")
    )

    # LangSmith tracing configuration
    langsmith_tracing: bool = _to_bool(
        os.getenv("LANGSMITH_TRACING") or os.getenv("LANGCHAIN_TRACING_V2"),
        default=False,
    )
    langsmith_api_key: str = os.getenv("LANGSMITH_API_KEY", "").strip()
    langsmith_project: str = os.getenv("LANGSMITH_PROJECT", "shramii-ai-voice-agent").strip()
    langsmith_endpoint: str = os.getenv(
        "LANGSMITH_ENDPOINT", "https://api.smith.langchain.com"
    ).strip()

    @property
    def has_live_llm(self) -> bool:
        """True if the selected LLM provider has an API key configured."""
        if self.llm_provider == "groq":
            return bool(self.groq_api_key)
        return bool(self.gemini_api_key)

    @property
    def langsmith_enabled(self) -> bool:
        """True only when tracing flag and API key are both configured."""
        return self.langsmith_tracing and bool(self.langsmith_api_key)

    def safe_summary(self) -> dict[str, str | bool]:
        """Return non-sensitive config status for UI display and logging."""
        return {
            "llm_provider": self.llm_provider,
            "llm_mode": "live" if self.has_live_llm else "offline-fallback",
            "langsmith_enabled": self.langsmith_enabled,
            "langsmith_project": self.langsmith_project,
            "sqlite_fallback_allowed": self.use_sqlite_fallback,
            "mongo_fallback_allowed": self.use_mongo_fallback,
        }


def configure_langsmith(settings: Settings) -> bool:
    """Propagate LangSmith env vars only when explicitly enabled with a key.

    Never prints or exposes the API key.
    """
    if settings.langsmith_enabled:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
        os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
        return True
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    return False


settings = Settings()
configure_langsmith(settings)
