import json
import uuid

import httpx
import pytest
import respx

from app.core.config import Settings
from app.llm.base import LLMError
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.workers.broker import broker
from app.workers.tasks import enqueue_document, enqueue_experiment


def _settings(base: str) -> Settings:
    return Settings(
        llm_provider="openai-compatible",
        openai_compatible_base_url=base,
        openai_compatible_api_key="sk-test",
        llm_model="test-model",
        llm_max_tokens=123,
    )


@respx.mock
async def test_openai_uses_max_completion_tokens() -> None:
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [{"message": {"content": "Answer [1]."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            },
        )
    )
    resp = await OpenAICompatibleProvider(_settings("https://api.openai.com/v1")).generate("sys", "user")
    body = json.loads(route.calls.last.request.content)
    assert body["max_completion_tokens"] == 123 and "max_tokens" not in body
    assert route.calls.last.request.headers["authorization"] == "Bearer sk-test"
    assert resp.text == "Answer [1]." and resp.input_tokens == 10 and resp.output_tokens == 3


@respx.mock
async def test_local_server_uses_max_tokens() -> None:
    route = respx.post("http://localhost:11434/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    )
    await OpenAICompatibleProvider(_settings("http://localhost:11434/v1")).generate("sys", "user")
    assert json.loads(route.calls.last.request.content)["max_tokens"] == 123


@respx.mock
async def test_http_error_includes_provider_message() -> None:
    respx.post("http://localhost:11434/v1/chat/completions").mock(
        return_value=httpx.Response(400, json={"error": {"message": "context length exceeded"}})
    )
    with pytest.raises(LLMError, match="HTTP 400 context length exceeded"):
        await OpenAICompatibleProvider(_settings("http://localhost:11434/v1")).generate("sys", "user")


@respx.mock
async def test_http_error_without_json_body() -> None:
    respx.post("http://localhost:11434/v1/chat/completions").mock(return_value=httpx.Response(503, text="down"))
    with pytest.raises(LLMError, match=r"^LLM endpoint returned HTTP 503$"):
        await OpenAICompatibleProvider(_settings("http://localhost:11434/v1")).generate("sys", "user")


@respx.mock
async def test_unreachable_endpoint() -> None:
    respx.post("http://localhost:11434/v1/chat/completions").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(LLMError, match="Cannot reach"):
        await OpenAICompatibleProvider(_settings("http://localhost:11434/v1")).generate("sys", "user")


def test_enqueue_sends_to_named_worker_queues() -> None:
    broker.flush_all()
    did, rid = uuid.uuid4(), uuid.uuid4()
    enqueue_document(did)
    enqueue_experiment(rid)
    assert broker.queues["documents"].qsize() == 1
    assert broker.queues["experiments"].qsize() == 1
    broker.flush_all()
