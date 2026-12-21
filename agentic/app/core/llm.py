"""Shared access to the chat model routed through app.llm.LLM (versioned prompts, cache, quota & usage)."""

import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, PrivateAttr

from app.core.config import get_settings
from app.core.exceptions import LLMUnavailableError
from app.core.gateway import Gateway, GatewayError
from app.llm import BudgetExhausted, GroqTransport, LLM
from app.prompts.loader import registry


class _GatewayModelError(LLMUnavailableError):
    pass


class UnifiedGatewayChatModel(BaseChatModel):
    """LangChain BaseChatModel backed by app.llm.LLM for centralized prompt versioning, caching, and usage."""

    prompt_name: str = "request_clarifier"
    prompt_version: int | None = None
    temperature: float = 0.0
    _llm: LLM = PrivateAttr()

    def __init__(self, llm: LLM, *, prompt_name: str = "request_clarifier",
                 prompt_version: int | None = None, temperature: float = 0.0, **kwargs: Any):
        super().__init__(prompt_name=prompt_name, prompt_version=prompt_version,
                         temperature=temperature, **kwargs)
        self._llm = llm

    @property
    def _llm_type(self) -> str:
        return "doxa_unified_llm"

    def _generate(self, messages: list[BaseMessage], stop: list[str] | None = None,
                  run_manager: Any = None, **kwargs: Any) -> ChatResult:
        version = self.prompt_version or registry().get(self.prompt_name, 1)
        lines = []
        for msg in messages:
            role = getattr(msg, "type", "user")
            content = msg.content if isinstance(msg.content, str) else json.dumps(msg.content, ensure_ascii=False)
            lines.append(f"[{role}] {content}")
        user_input = "\n".join(lines).strip() or "hello"
        try:
            res = self._llm.call(
                prompt_name=self.prompt_name,
                prompt_version=version,
                user_input=user_input,
                temperature=self.temperature,
            )
        except (GatewayError, BudgetExhausted) as exc:
            raise _GatewayModelError(str(exc)) from exc
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=res.text))])

    def with_structured_output(self, schema: type[BaseModel], **kwargs: Any):
        def _parse(messages: list[BaseMessage]) -> BaseModel:
            schema_hint = json.dumps(schema.model_json_schema(), ensure_ascii=False)
            prompted = [*messages, AIMessage(content=f"Return valid JSON matching schema: {schema_hint}")]
            result = self.invoke(prompted)
            raw = clean_reply(str(result.content))
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            payload = match.group(0) if match else raw
            try:
                return schema.model_validate_json(payload)
            except Exception as exc:
                raise _GatewayModelError("Invalid structured model response.") from exc

        return RunnableLambda(_parse)


def get_chat_model(*, prompt_name: str = "request_clarifier",
                   prompt_version: int | None = None,
                   run_id: str | None = None) -> BaseChatModel:
    settings = get_settings()
    if settings.llm_provider == "openai_compatible":
        try:
            transport = Gateway()
        except GatewayError as exc:
            raise LLMUnavailableError(str(exc)) from exc
    else:
        if not settings.api_key:
            raise LLMUnavailableError("No API key: set LLM_API_KEY (or GROQ_API_KEY) in agentic/.env.")
        from groq import Groq
        transport = GroqTransport(Groq(api_key=settings.api_key), settings.model_name)
    llm = LLM(transport, run_id=run_id)
    return UnifiedGatewayChatModel(
        llm,
        prompt_name=prompt_name,
        prompt_version=prompt_version,
        temperature=float(settings.llm_temperature),
    )


def get_agent_model() -> BaseChatModel:
    """Native chat model with tool calling, for the agents (chat assistant, orchestrator team, interview kits).

    UnifiedGatewayChatModel above flattens messages into one prompt and has no tool calling: right for single-shot
    calls, but a tool-loop agent needs real tool calls and its own system prompt. Same key, gateway and model.
    """
    settings = get_settings()
    if not settings.api_key:
        raise LLMUnavailableError("No API key: set LLM_API_KEY in agentic/.env.")
    from app.core.metered import Metered
    from app.limits import LIMITS
    common = dict(api_key=settings.api_key, model=settings.model_name, temperature=settings.llm_temperature,
                  max_retries=0, timeout=settings.llm_timeout_seconds, max_tokens=LIMITS.max_output_tokens,
                  disable_streaming=True, cache=False)
    if settings.llm_provider == "openai_compatible":
        if not settings.llm_base_url:
            raise LLMUnavailableError("LLM_BASE_URL is not set: add the provider's address to agentic/.env.")
        from langchain_openai import ChatOpenAI  # imported here so tests run without any provider

        class MeteredOpenAI(Metered, ChatOpenAI):
            pass
        return MeteredOpenAI(base_url=settings.llm_base_url, **common)
    from langchain_groq import ChatGroq

    class MeteredGroq(Metered, ChatGroq):
        pass
    return MeteredGroq(**common)


_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)


def clean_reply(text: str) -> str:
    """Some models (e.g. Qwen) write their reasoning in <think> tags before the answer: keep only the answer."""
    return _THINKING.sub("", text).strip()
