"""RAG generation path with a (fake) configured LLM.

The extractive path is covered in ``test_api.py``; here we verify what happens when an LLM
answers: citation attribution, invalid markers, the INSUFFICIENT_EVIDENCE protocol, provider
errors (nothing may be persisted), and answer generation inside experiment runs.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.llm.base import LLMError, LLMRefusalError
from app.rag.prompt import INSUFFICIENT, SYSTEM_PROMPT
from tests.integration.helpers import FakeLLM, collection_with_paper, run_experiment

pytestmark = pytest.mark.integration

ASK = {"question": "What are the limitations of the evaluation?", "strategy": "sa_bcrag", "budget": 400}


@pytest.fixture
def use_llm(monkeypatch: pytest.MonkeyPatch) -> Callable[[FakeLLM], FakeLLM]:
    def install(llm: FakeLLM) -> FakeLLM:
        monkeypatch.setattr("app.rag.service.get_llm", lambda: llm)
        monkeypatch.setattr("app.evaluation.runner.get_llm", lambda: llm)
        return llm

    return install


async def _session(client: AsyncClient) -> tuple[str, str, str]:
    cid, doc_id = await collection_with_paper(client)
    sid = (await client.post("/api/v1/analysis/sessions", json={"collection_id": cid})).json()["id"]
    return cid, doc_id, sid


async def test_generated_answer_attributes_cited_sources(client: AsyncClient, use_llm) -> None:
    llm = use_llm(FakeLLM("The evaluation uses a toy corpus [1]. Budgets were small [2]."))
    _, doc_id, sid = await _session(client)

    r = await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json=ASK)
    assert r.status_code == 200, r.text
    ans = r.json()["answer"]
    assert ans["answer_mode"] == "generated"
    assert ans["llm_model"] == "fake-model-1"
    assert ans["usage"] == {"input_tokens": 100, "output_tokens": 20, "stop_reason": "end_turn"}
    assert ans["context_tokens"] <= ASK["budget"]

    # the prompt sent to the model is the grounded one, with numbered sources and the question
    system, user = llm.calls[0]
    assert system == SYSTEM_PROMPT
    assert "[1] Synthetic budgeted RAG paper" in user and user.rstrip().endswith(ASK["question"])

    cits = {c["marker"]: c for c in ans["citations"]}
    assert len(cits) >= 2, "fixture paper should yield at least two context chunks"
    assert cits[1]["cited_in_answer"] and cits[2]["cited_in_answer"]
    assert not any(c["cited_in_answer"] for m, c in cits.items() if m > 2)
    assert all(c["document_id"] == doc_id and c["document_title"] for c in cits.values())
    assert ans["diagnostics"]["citation_validity"] == 1.0
    assert ans["diagnostics"]["invalid_citation_markers"] == []

    # the session title is derived from the first question
    session = (await client.get(f"/api/v1/analysis/sessions/{sid}")).json()
    assert session["title"] == ASK["question"] and len(session["messages"]) == 2


async def test_invalid_markers_are_reported_not_attributed(client: AsyncClient, use_llm) -> None:
    use_llm(FakeLLM("Supported [1]. Hallucinated source [99]."))
    _, _, sid = await _session(client)
    ans = (await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json=ASK)).json()["answer"]
    assert ans["answer_mode"] == "generated"
    assert ans["diagnostics"]["invalid_citation_markers"] == [99]
    assert ans["diagnostics"]["citation_validity"] == pytest.approx(0.5)
    assert [c["marker"] for c in ans["citations"] if c["cited_in_answer"]] == [1]


async def test_answer_without_markers_gets_a_warning(client: AsyncClient, use_llm) -> None:
    use_llm(FakeLLM("An answer with no citations at all."))
    _, _, sid = await _session(client)
    ans = (await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json=ASK)).json()["answer"]
    assert ans["answer_mode"] == "generated"
    assert "no citation markers" in ans["diagnostics"]["warning"]
    assert not any(c["cited_in_answer"] for c in ans["citations"])


async def test_model_reports_insufficient_evidence(client: AsyncClient, use_llm) -> None:
    use_llm(FakeLLM(f"{INSUFFICIENT}\nThe excerpts do not report any user study."))
    _, _, sid = await _session(client)
    ans = (await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json=ASK)).json()["answer"]
    assert ans["answer_mode"] == "insufficient_evidence"
    assert INSUFFICIENT not in ans["content"]
    assert "do not report any user study" in ans["content"]
    assert not any(c["cited_in_answer"] for c in ans["citations"])


async def test_low_similarity_short_circuits_without_calling_llm(
    client: AsyncClient, use_llm, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = use_llm(FakeLLM())
    _, _, sid = await _session(client)
    monkeypatch.setattr(get_settings(), "min_evidence_similarity", 1.01)
    ans = (await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json=ASK)).json()["answer"]
    assert ans["answer_mode"] == "insufficient_evidence"
    assert ans["citations"] == [] and ans["context_tokens"] == 0
    assert llm.calls == []


async def test_explicit_extractive_mode_does_not_call_llm(client: AsyncClient, use_llm) -> None:
    llm = use_llm(FakeLLM())
    _, _, sid = await _session(client)
    r = await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json={**ASK, "mode": "extractive"})
    assert r.json()["answer"]["answer_mode"] == "extractive"
    assert llm.calls == []


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (LLMError("Anthropic rate limit reached"), 502, "external_service_error"),
        (LLMRefusalError("The model declined to answer this request"), 422, "validation_error"),
    ],
)
async def test_provider_errors_map_to_envelope_and_persist_nothing(
    client: AsyncClient, use_llm, error: Exception, status: int, code: str
) -> None:
    use_llm(FakeLLM(error=error))
    _, _, sid = await _session(client)
    r = await client.post(f"/api/v1/analysis/sessions/{sid}/ask", json=ASK)
    assert r.status_code == status
    assert r.json()["error"]["code"] == code and r.json()["error"]["message"] == str(error)
    session = (await client.get(f"/api/v1/analysis/sessions/{sid}")).json()
    assert session["messages"] == [], "a failed generation must not leave a dangling question"


async def test_experiment_with_generated_answers_and_ground_truth(client: AsyncClient, use_llm) -> None:
    use_llm(FakeLLM("Greedy selection under a token budget [1]."))
    cid, doc_id = await collection_with_paper(client)
    chunks = (await client.get(f"/api/v1/documents/{doc_id}/chunks")).json()["items"]
    relevant = [chunks[0]["id"]]
    r = await client.post(
        "/api/v1/experiments",
        json={
            "name": "with answers",
            "collection_id": cid,
            "strategies": ["top_k", "sa_bcrag"],
            "budgets": [300],
            "generate_answers": True,
            "dataset": [
                {
                    "query": "Which optimizer is proposed?",
                    "reference_answer": "A greedy optimizer under a token budget.",
                    "relevant_chunk_ids": relevant,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    run = (await client.post(f"/api/v1/experiments/{r.json()['id']}/runs")).json()
    await run_experiment(run["id"])
    detail = (await client.get(f"/api/v1/experiments/runs/{run['id']}")).json()
    assert detail["status"] == "completed", detail["error_message"]
    for res in detail["results"]:
        m = res["metrics"]
        assert res["answer"] == "Greedy selection under a token budget [1]."
        assert m["citation_validity"]["available"] and m["citation_validity"]["value"] == 1.0
        assert m["answer_token_f1"]["available"] and 0 < m["answer_token_f1"]["value"] <= 1
        assert m["evidence_recall"]["available"] and m["evidence_recall"]["value"] in (0.0, 1.0)
        assert m["faithfulness"]["available"] is False  # judge metrics are never estimated
    assert "answer_token_f1" not in detail["summary"]["unavailable_metrics"]


async def test_experiment_generate_without_llm_fails_clearly(client: AsyncClient) -> None:
    cid, _ = await collection_with_paper(client)
    eid = (
        await client.post(
            "/api/v1/experiments",
            json={
                "name": "no llm",
                "collection_id": cid,
                "strategies": ["top_k"],
                "budgets": [200],
                "generate_answers": True,
                "dataset": [{"query": "What is proposed?"}],
            },
        )
    ).json()["id"]
    run = (await client.post(f"/api/v1/experiments/{eid}/runs")).json()
    await run_experiment(run["id"])
    detail = (await client.get(f"/api/v1/experiments/runs/{run['id']}")).json()
    assert detail["status"] == "failed"
    assert "no LLM provider is configured" in detail["error_message"]
    assert detail["results"] == []
