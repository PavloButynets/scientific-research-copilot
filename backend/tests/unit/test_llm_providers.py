"""Anthropic provider (HTTP mocked with an in-memory transport), LLM factory and prompt construction."""

from __future__ import annotations

import json
from collections.abc import Callable

import anthropic
import httpx2 as httpx  # the Anthropic SDK 2.x is built on httpx2
import pytest

from app.core.config import Settings, get_settings
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMError, LLMRefusalError
from app.llm.factory import get_llm
from app.optimization.base import Candidate
from app.rag.prompt import INSUFFICIENT, SYSTEM_PROMPT, build_user_prompt, format_source, prompt_overhead_tokens

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    """httpx MockTransport handler that records requests; nothing can reach the network."""

    def __init__(self, respond: Handler) -> None:
        self.respond = respond
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.respond(request)


def _provider(handler: Recorder, model: str = "claude-opus-5-5") -> AnthropicProvider:
    p = AnthropicProvider(
        Settings(llm_provider="anthropic", anthropic_api_key="sk-ant-test", llm_model=model, llm_max_tokens=321)
    )
    p._client = anthropic.AsyncAnthropic(
        api_key="sk-ant-test",
        base_url="https://api.anthropic.test",
        max_retries=0,  # no backoff sleeps in unit tests
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    return p


def _message(content: list[dict], stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 50, "output_tokens": 7},
    }


async def test_anthropic_request_shape_and_text_extraction() -> None:
    rec = Recorder(
        lambda _: httpx.Response(
            200,
            json=_message(
                [
                    {"type": "thinking", "thinking": "hidden reasoning", "signature": "sig"},
                    {"type": "text", "text": "Grounded answer "},
                    {"type": "text", "text": "[1]."},
                ]
            ),
        )
    )
    resp = await _provider(rec).generate("system prompt", "user prompt")
    assert resp.text == "Grounded answer [1]."  # thinking blocks are never shown as the answer
    assert (resp.input_tokens, resp.output_tokens, resp.stop_reason) == (50, 7, "end_turn")

    req = rec.requests[-1]
    assert req.url.path == "/v1/messages"
    body = json.loads(req.content)
    assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 321
    assert body["system"] == "system prompt"
    assert body["messages"] == [{"role": "user", "content": "user prompt"}]
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"] == {"effort": get_settings().llm_effort}
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in req.headers["anthropic-beta"]
    assert "sk-ant-test" in (req.headers.get("x-api-key") or req.headers.get("authorization", ""))
    assert "x-airia-key" not in req.headers  # no headers leak in from the developer shell


async def test_anthropic_fallback_only_for_supported_models() -> None:
    rec = Recorder(lambda _: httpx.Response(200, json=_message([{"type": "text", "text": "ok"}])))
    await _provider(rec, "claude-haiku-5-5").generate("s", "u")
    assert "fallbacks" not in json.loads(rec.requests[-1].content)
    assert "server-side-fallback" not in rec.requests[-1].headers.get("anthropic-beta", "")


async def test_anthropic_refusal() -> None:
    rec = Recorder(lambda _: httpx.Response(200, json=_message([], stop_reason="refusal")))
    with pytest.raises(LLMRefusalError):
        await _provider(rec).generate("s", "u")


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (429, "rate limit"),
        (401, "ANTHROPIC_API_KEY"),
        (500, "Anthropic API error 500"),
    ],
)
async def test_anthropic_http_errors_map_to_llm_error(status: int, message: str) -> None:
    rec = Recorder(lambda _: httpx.Response(status, json={"type": "error", "error": {"type": "x", "message": "boom"}}))
    with pytest.raises(LLMError, match=message) as err:
        await _provider(rec).generate("s", "u")
    assert not isinstance(err.value, LLMRefusalError)


async def test_anthropic_connection_error() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(LLMError, match="Cannot reach"):
        await _provider(Recorder(down)).generate("s", "u")


def test_anthropic_provider_uses_settings() -> None:
    p = AnthropicProvider(
        Settings(llm_provider="anthropic", anthropic_api_key="k", llm_model="claude-sonnet-5-5", llm_effort="high")
    )
    assert (p.model, p.effort) == ("claude-sonnet-5-5", "high")


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"llm_provider": "none"}, None),
        ({"llm_provider": "anthropic", "anthropic_api_key": ""}, None),
        ({"llm_provider": "anthropic", "anthropic_api_key": "k"}, "AnthropicProvider"),
        ({"llm_provider": "openai-compatible", "openai_compatible_base_url": ""}, None),
        (
            {"llm_provider": "openai-compatible", "openai_compatible_base_url": "http://localhost:11434/v1"},
            "OpenAICompatibleProvider",
        ),
    ],
)
def test_llm_factory(monkeypatch: pytest.MonkeyPatch, overrides: dict, expected: str | None) -> None:
    s = get_settings()
    for k, v in overrides.items():
        monkeypatch.setattr(s, k, v)
    get_llm.cache_clear()
    try:
        llm = get_llm()
        assert (type(llm).__name__ if llm else None) == expected
    finally:
        get_llm.cache_clear()


def _cand(cid: str, **kw) -> Candidate:
    base = {
        "chunk_id": cid,
        "document_id": "d1",
        "text": f"text of {cid}",
        "token_count": 5,
        "relevance": 0.5,
        "section": "methods",
        "page_start": 3,
        "page_end": 3,
        "metadata": {"document_title": "Paper A"},
    }
    base.update(kw)
    return Candidate(**base)


@pytest.mark.parametrize(
    ("kw", "header"),
    [
        ({}, "[2] Paper A, p. 3, section: methods"),
        ({"page_end": 5}, "[2] Paper A, pp. 3-5, section: methods"),
        ({"page_start": None, "page_end": None, "section": "other"}, "[2] Paper A"),
        ({"metadata": {}}, "[2] Untitled document, p. 3, section: methods"),
    ],
)
def test_format_source(kw: dict, header: str) -> None:
    out = format_source(2, _cand("c", **kw))
    assert out.splitlines() == [header, "text of c"]


def test_user_prompt_numbers_sources_in_context_order() -> None:
    prompt = build_user_prompt("Why?", [_cand("a"), _cand("b")])
    assert (
        prompt.index("[1] Paper A")
        < prompt.index("text of a")
        < prompt.index("[2] Paper A")
        < prompt.index("text of b")
    )
    assert prompt.endswith("Question: Why?")


def test_system_prompt_contract() -> None:
    assert INSUFFICIENT in SYSTEM_PROMPT and "ONLY the numbered source excerpts" in SYSTEM_PROMPT
    assert prompt_overhead_tokens("a longer question here") > prompt_overhead_tokens("q")
