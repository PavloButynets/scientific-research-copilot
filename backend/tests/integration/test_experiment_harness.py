"""The experiment harness against a real database: corpus resolution and frozen candidate pools."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.db.session import get_sessionmaker
from tests.integration.helpers import collection_with_paper

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments.lib.dataset import ResearchDataset  # noqa: E402
from experiments.lib.pools import PoolRecord, freeze_pools, resolve_corpus  # noqa: E402

pytestmark = pytest.mark.integration

ANN = {"method": "synthetic", "annotators": ["test"]}


def dataset() -> ResearchDataset:
    return ResearchDataset.model_validate(
        {
            "name": "db-test",
            "version": "1",
            "is_demo": True,
            "corpus": [
                {"doc_key": "paper", "title": "Synthetic budgeted RAG paper"},
                {"doc_key": "absent", "title": "A paper that was never ingested"},
            ],
            "items": [
                {
                    "id": "q1",
                    "split": "test",
                    "question": "What evidence recall did the greedy optimizer achieve?",
                    "question_type": "numerical",
                    "difficulty": "easy",
                    "scope": "single_document",
                    "answerable": True,
                    "required_documents": ["paper"],
                    "reference_answer": "81.5% evidence recall versus 72.0% for top-k.",
                    "short_answer": "81.5",
                    "evidence": [
                        {
                            "id": "e1",
                            "doc_key": "paper",
                            "quote": "The greedy optimizer achieved 81.5% evidence recall compared with 72.0%",
                        }
                    ],
                    "claims": [{"id": "c1", "text": "81.5% evidence recall", "supporting_evidence": ["e1"]}],
                    "annotation": ANN,
                },
                {
                    "id": "q2",
                    "split": "test",
                    "question": "What does the absent paper conclude?",
                    "question_type": "results",
                    "difficulty": "easy",
                    "scope": "single_document",
                    "answerable": True,
                    "required_documents": ["absent"],
                    "reference_answer": "unknown",
                    "evidence": [{"id": "e1", "doc_key": "absent", "quote": "some text that is missing"}],
                    "claims": [{"id": "c1", "text": "unknown", "supporting_evidence": ["e1"]}],
                    "annotation": ANN,
                },
            ],
        }
    )


async def test_freeze_pools_resolves_corpus_and_logs_missing_documents(client: AsyncClient) -> None:
    from experiments.lib.metrics import MatchConfig, support_map

    _cid, doc_id = await collection_with_paper(client)
    ds = dataset()
    async with get_sessionmaker()() as db:
        res = await resolve_corpus(db, ds, None)
        assert str(res.doc_ids["paper"]) == doc_id
        assert "absent" in res.missing
        pools, errors = await freeze_pools(db, ds, ds.items, res, pool_size=10)
    assert [p.item_id for p in pools] == ["q1"]
    assert errors and errors[0]["item_id"] == "q2" and "absent" in errors[0]["detail"]
    pool = pools[0]
    assert 0 < len(pool.candidates) <= 10
    assert all(c.metadata["doc_key"] == "paper" for c in pool.candidates)
    assert pool.query_embedding is not None and pool.retrieval_ms and pool.retrieval_ms > 0
    # the gold quote is found in the frozen pool
    assert support_map(pool.candidates, ds.items[0], MatchConfig())
    # round trip through JSON keeps the hash (what every arm later verifies)
    again = PoolRecord.from_json(pool.to_json())
    assert again.pool_hash == pool.pool_hash
