"""Generic OpenAI-compatible chat-completions endpoint (e.g. a local Ollama / vLLM server)."""

from __future__ import annotations

import contextlib

import httpx

from app.core.config import Settings
from app.llm.base import LLMError, LLMProvider, LLMResponse


class OpenAICompatibleProvider(LLMProvider):
    name = "openai-compatible"

    def __init__(self, settings: Settings) -> None:
        assert settings.openai_compatible_base_url
        self.base_url = settings.openai_compatible_base_url.rstrip("/")
        self.api_key = settings.openai_compatible_api_key
        self.model = settings.llm_model
        self.max_tokens = settings.llm_max_tokens
        self.timeout = settings.llm_timeout_s
        param = settings.openai_compatible_token_param
        if param == "auto":
            param = "max_completion_tokens" if "api.openai.com" in self.base_url else "max_tokens"
        self.token_param = param

    async def generate(self, system: str, user: str) -> LLMResponse:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        payload = {
            "model": self.model,
            self.token_param: self.max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPStatusError as exc:
            detail = ""
            with contextlib.suppress(ValueError, AttributeError):
                detail = (exc.response.json().get("error") or {}).get("message", "")[:300]
            raise LLMError(f"LLM endpoint returned HTTP {exc.response.status_code} {detail}".strip()) from exc
        except httpx.TransportError as exc:
            raise LLMError("Cannot reach the configured LLM endpoint") from exc
        choice = (data.get("choices") or [{}])[0]
        usage = data.get("usage") or {}
        return LLMResponse(
            text=((choice.get("message") or {}).get("content") or "").strip(),
            model=data.get("model", self.model),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            stop_reason=choice.get("finish_reason"),
        )
