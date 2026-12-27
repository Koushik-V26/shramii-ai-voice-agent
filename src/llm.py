"""Configurable LangChain LLM factory (Gemini or Groq) with safe offline fallback.

If an API key is configured for the selected provider, we use LangChain's
chat model wrappers (`ChatGoogleGenerativeAI` or `ChatGroq`) with structured
output (`with_structured_output`). When no API key is present (for example,
during local grading or CI), the agents automatically fall back to clean,
deterministic rule-based logic so the entire LangGraph pipeline remains 100%
functional and testable.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from src.config import Settings, settings

logger = logging.getLogger(__name__)


def get_chat_model(config: Settings = settings) -> Optional[Any]:
    """Return a configured LangChain ChatModel or None if no key is available."""
    provider = config.llm_provider
    model_name = config.groq_model if provider == "groq" else config.gemini_model

    try:
        if provider == "gemini" and config.gemini_api_key:
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=config.gemini_model,
                google_api_key=config.gemini_api_key,
                temperature=0.0,
                max_retries=2,
            )
        if provider == "groq" and config.groq_api_key:
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=config.groq_model,
                groq_api_key=config.groq_api_key,
                temperature=0.0,
                max_retries=2,
            )
    except Exception as exc:
        logger.warning(
            "LLM initialization failed (provider=%s, model=%s, stage=model_init, error=%s). Falling back to offline rules.",
            provider,
            model_name,
            type(exc).__name__,
        )
        return None

    return None
