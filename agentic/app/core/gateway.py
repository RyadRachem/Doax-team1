"""Chat completions for the ETIC gateway. No implicit fallback to another provider."""
import os
import re
from pathlib import Path
from typing import Literal

import httpx
from app.limits import LIMITS, demo
from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr, ValidationError

BASE_URL = "https://ai-gateway.etic-club.com/v1"
MODEL = "ai-grid/Qwen/Qwen4-35B-A3B"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class GatewayError(Exception):
    """Only fixed, local error messages may be surfaced to the caller."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


class _Message(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Usage(BaseModel):
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)


class _Completion(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    usage: _Usage | None = None


def _read_reply(response: httpx.Response) -> tuple[str, int | None, int | None]:
    status = response.status_code
    if status in (401, 403):
        raise GatewayError("authentication", "Check LLM_API_KEY and gateway access.")
    if status in (402, 429):
        if status == 402 or "quota" in response.text.casefold() or "budget" in response.text.casefold():
            raise GatewayError("quota", "Gateway quota exhausted. Check the team balance.")
        raise GatewayError("rate_limit", "Gateway rate limited the request. Wait before retrying.")
    if status in (408, 504):
        raise GatewayError("timeout", "Gateway request timed out.")
    if not response.is_success:
        raise GatewayError("http_error", f"Gateway returned HTTP {status}.")
    try:
        parsed = _Completion.model_validate_json(response.content)
        choice = parsed.choices[0]
    except ValidationError:
        raise GatewayError("invalid_response", "Malformed chat completion.") from None
    if choice.finish_reason not in (None, "stop"):
        raise GatewayError("incomplete", "Gateway did not finish the reply.")
    content = re.sub(r"<think>.*?</think>", "", choice.message.content, flags=re.DOTALL).strip()
    if not content or "<think>" in content or "</think>" in content:
        raise GatewayError("invalid_response", "No usable assistant answer.")
    usage = parsed.usage or _Usage()
    return content, usage.prompt_tokens, usage.completion_tokens


class Gateway:
    provider = "etic"
    model = MODEL
    max_tokens = None

    def __init__(self, *, env_file: Path = ENV_FILE, transport: httpx.BaseTransport | None = None):
        values = dotenv_values(env_file, interpolate=False)

        def setting(name: str, default: str = "") -> str:
            return (os.environ.get(name, values.get(name)) or default).strip()

        # Pin the destination and model. Never forward credentials to a different base URL.
        if (setting("LLM_BASE_URL", BASE_URL).rstrip("/") != BASE_URL
                or setting("LLM_MODEL", MODEL) != MODEL
                or setting("LLM_PROVIDER", "openai_compatible") != "openai_compatible"):
            raise GatewayError("configuration", "Check the organizer settings in agentic/.env.example.")
        key = setting("LLM_API_KEY")
        if not key or key.lower() in {"your_api_key", "your-api-key", "<your key>"}:
            raise GatewayError("configuration", "Set LLM_API_KEY in agentic/.env.")
        if not key.isascii() or not key.isprintable() or " " in key:
            raise GatewayError("configuration", "Use the raw LLM_API_KEY without a Bearer prefix.")
        self._key = SecretStr(key)
        self._transport = transport

    def _complete(self, messages, temperature, *, json_mode):
        """Send only messages the caller explicitly supplies. One request, no automatic retries."""
        if not messages or any(m.get("role") not in ("system", "user", "assistant")
                               or not isinstance(m.get("content"), str)
                               or not m["content"].strip() for m in messages):
            raise GatewayError("input", "Provide nonempty chat messages with a valid role.")
        body = {"model": MODEL, "temperature": temperature, "messages": [{"role": m["role"], "content": m["content"]}
                                             for m in messages]}
        cap = LIMITS.demo_output_tokens if demo() else LIMITS.max_output_tokens
        body["max_tokens"] = min(cap, self.max_tokens or cap)
        try:
            with httpx.Client(timeout=httpx.Timeout(LIMITS.timeout_seconds, connect=10), follow_redirects=False,
                              transport=self._transport) as client:
                response = client.post(BASE_URL + "/chat/completions", json=body,
                                       headers={"Authorization": "Bearer " + self._key.get_secret_value()})
        except httpx.TimeoutException:
            raise GatewayError("timeout", "Gateway request timed out.") from None
        except httpx.HTTPError:
            raise GatewayError("connection", "Could not communicate with the gateway.") from None
        reply, incoming, outgoing = _read_reply(response)
        if self._key.get_secret_value() in reply:
            raise GatewayError("invalid_response", "Gateway returned unsafe output.")
        return reply, incoming, outgoing
