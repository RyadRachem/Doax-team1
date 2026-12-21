"""Shared access to the chat model. The rest of the code never imports a provider directly."""

import re

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import get_settings
from app.core.exceptions import LLMUnavailableError


def get_chat_model() -> BaseChatModel:
    settings = get_settings()
    if not settings.api_key:
        raise LLMUnavailableError("No API key: set LLM_API_KEY (or GROQ_API_KEY) in agentic/.env.")

    # max_retries makes the client back off and retry on rate limits (HTTP 429) and timeouts.
    common = dict(api_key=settings.api_key, model=settings.model_name, temperature=settings.llm_temperature,
                  max_retries=settings.llm_max_retries, timeout=settings.llm_timeout_seconds)

    if settings.llm_provider == "openai_compatible":
        if not settings.llm_base_url:
            raise LLMUnavailableError("LLM_BASE_URL is not set: add the provider's address to agentic/.env.")
        from langchain_openai import ChatOpenAI  # imported here so tests run without any provider

        return ChatOpenAI(base_url=settings.llm_base_url, **common)

    from langchain_groq import ChatGroq

    return ChatGroq(**common)


_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)


def clean_reply(text: str) -> str:
    """Some models (e.g. Qwen) write their reasoning in <think> tags before the answer: keep only the answer."""
    return _THINKING.sub("", text).strip()
