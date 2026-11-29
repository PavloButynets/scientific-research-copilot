import copy
import json

import pytest

from experiments.lib.dataset import (
    DatasetError,
    ResearchDataset,
    assign_splits,
    dataset_hash,
    document_clusters,
    json_schema,
    load_dataset,
    warnings_for,
)


def raw(demo_path):
    return json.loads(demo_path.read_text())


def test_demo_dataset_is_valid_and_flagged(demo_ds):
    assert demo_ds.is_demo
    assert {it.question_type.value for it in demo_ds.items} >= {
        "definition",
        "methodology",
        "results",
        "numerical",
        "limitations",
        "comparison",
        "synthesis",
        "unanswerable",
    }
    w = warnings_for(demo_ds)
    assert any("is_demo" in x for x in w)
    assert any("not marked reviewed" in x for x in w)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda d: d["items"][2].update(evidence=[{"id": "e1", "doc_key": "alpha", "quote": "some quote text"}]),
            "unanswerable items must not have evidence",
        ),
        (lambda d: d["items"][0]["evidence"][0].update(doc_key="beta"), "not in required_documents"),
        (lambda d: d["items"][0]["claims"][0].update(supporting_evidence=["nope"]), "unknown evidence"),
        (lambda d: d["items"][2].update(required_documents=["missing"]), "unknown documents"),
        (lambda d: d["items"][0].update(reference_answer=None), "need a reference_answer"),
        (lambda d: d["items"][6].update(required_documents=["beta"]), "at least two required documents"),
        (
            lambda d: d["items"].append(copy.deepcopy(d["items"][0]) | {"id": "x", "split": "test"}),
            "leakage across dev/test",
        ),
        (lambda d: d["items"].append(copy.deepcopy(d["items"][0])), "duplicate item ids"),
        (lambda d: d["items"][0].update(question_type="nonsense"), "question_type"),
    ],
)
def test_invalid_datasets_give_readable_errors(tmp_path, demo_path, mutate, message):
    d = raw(demo_path)
    mutate(d)
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(d))
    with pytest.raises(DatasetError, match=message):
        load_dataset(p)


def test_error_message_names_the_item(tmp_path, demo_path):
    d = raw(demo_path)
    d["items"][3]["evidence"][0]["quote"] = "short"
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(d))
    with pytest.raises(DatasetError, match="demo-meth-1"):
        load_dataset(p)


def test_hash_ignores_formatting(tmp_path, demo_path):
    d = raw(demo_path)
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps(d, indent=2))
    b.write_text(json.dumps(d, separators=(",", ":"), sort_keys=True))
    assert dataset_hash(a) == dataset_hash(b)
    d["items"][0]["question"] += "?"
    b.write_text(json.dumps(d))
    assert dataset_hash(a) != dataset_hash(b)


def test_assign_splits_never_shares_a_document_cluster(demo_path):
    out = assign_splits(raw(demo_path), dev_ratio=0.3, seed=1)
    ds = ResearchDataset.model_validate(out)
    clusters = document_clusters(ds.items)
    by_cluster = {}
    for it in ds.items:
        by_cluster.setdefault(clusters[it.id], set()).add(it.split)
    assert all(len(s) == 1 for s in by_cluster.values())
    assert assign_splits(raw(demo_path), 0.3, 1) == out  # deterministic
    assert not any("both dev and test" in w for w in warnings_for(ds))


def test_multi_document_items_join_clusters(demo_ds):
    c = document_clusters(demo_ds.items)
    assert c["demo-cmp-1"] == c["demo-meth-1"] == c["demo-def-2"]  # beta and gamma linked by multi-doc items
    assert c["demo-def-1"] != c["demo-meth-1"]


def test_near_duplicate_warning(tmp_path, demo_path):
    d = raw(demo_path)
    dup = copy.deepcopy(d["items"][0]) | {
        "id": "near",
        "question": "What is a lattice sieve in the Alpha paper, exactly?",
    }
    d["items"].append(dup)
    p = tmp_path / "d.json"
    p.write_text(json.dumps(d))
    assert any("near-duplicate" in w for w in warnings_for(load_dataset(p)))


def test_json_schema_exported(demo_path):
    s = json_schema()
    assert "items" in s["properties"]
    exported = demo_path.parents[1] / "schema" / "research-dataset.schema.json"
    assert json.loads(exported.read_text()) == s, "run `python -m experiments schema` after changing the schema"


def test_review_roundtrip(tmp_path, demo_path):
    import csv

    from experiments.cli import main

    sheet = tmp_path / "review.csv"
    assert main(["export-review", str(demo_path), "--out", str(sheet)]) == 0
    rows = list(csv.DictReader(sheet.open()))
    assert len(rows) == 10 and rows[0]["evidence"].startswith("[e1]")
    rows[0]["decision"] = "ok"
    rows[1]["decision"] = "drop"
    rows[3]["reference_answer"] = "Edited answer."
    with sheet.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    out = tmp_path / "reviewed.json"
    assert main(["apply-review", str(demo_path), str(sheet), "--reviewer", "r1", "--out", str(out)]) == 0
    ds = load_dataset(out)
    assert len(ds.items) == 9
    first = next(i for i in ds.items if i.id == rows[0]["id"])
    assert first.annotation.reviewed and "r1" in first.annotation.annotators
    assert next(i for i in ds.items if i.id == rows[3]["id"]).reference_answer == "Edited answer."
    assert sum(i.annotation.reviewed for i in ds.items) == 1


def test_review_rejects_bad_decision(tmp_path, demo_path):
    import csv

    from experiments.lib.review import apply_review, export_review

    sheet = tmp_path / "r.csv"
    export_review(load_dataset(demo_path), sheet)
    rows = list(csv.DictReader(sheet.open()))
    rows[0]["decision"] = "maybe"
    with sheet.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(ValueError, match="decision must be"):
        apply_review(json.loads(demo_path.read_text()), sheet, "r1")
