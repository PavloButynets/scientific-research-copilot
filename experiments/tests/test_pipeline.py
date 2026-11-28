"""End-to-end harness tests on synthetic frozen pools: no DB, no network, no API key."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm.base import LLMResponse
from experiments.cli import main
from experiments.lib import artifacts as art
from experiments.lib import runner


def run_cli(*args: str) -> int:
    return main([str(a) for a in args])


def only_run(out: Path) -> Path:
    dirs = [p for p in out.iterdir() if p.is_dir()]
    assert len(dirs) == 1, dirs
    return dirs[0]


@pytest.fixture
def context_run(tmp_path, small_config, demo_path, pools_file) -> Path:
    out = tmp_path / "runs"
    assert (
        run_cli(
            "run",
            "--config",
            small_config,
            "--dataset",
            demo_path,
            "--split",
            "test",
            "--pools",
            pools_file,
            "--output",
            out,
        )
        == 0
    )
    return only_run(out)


def test_context_run_writes_every_artifact(context_run):
    for name in (
        "manifest.json",
        "config.json",
        "dataset-summary.json",
        "candidates.jsonl",
        "selections.jsonl",
        "metrics.jsonl",
        "metrics.csv",
        "statistics.json",
        "report.md",
    ):
        assert (context_run / name).exists(), name
    m = art.read_json(context_run / "manifest.json")
    assert m["status"] == "completed" and m["git"]["commit"] and m["dataset"]["is_demo"]
    assert "settings" in m["environment"]
    text = json.dumps(m) + (context_run / "config.json").read_text()
    assert "api_key" not in text.lower()


def test_every_arm_sees_the_same_pool_and_respects_the_budget(context_run):
    sels = list(art.read_jsonl(context_run / "selections.jsonl"))
    by_item: dict[str, set[str]] = {}
    for s in sels:
        assert s["context_tokens"] <= s["budget"]
        by_item.setdefault(s["item_id"], set()).add(s["pool_hash"])
    assert all(len(h) == 1 for h in by_item.values())
    pools = runner.load_pools(context_run / "candidates.jsonl")
    for s in sels:
        ids = {c.chunk_id for c in pools[s["item_id"]].candidates}
        assert set(s["selected"]) <= ids
    arms = {s["arm"] for s in sels}
    assert arms == {"sa_bcrag", "top_k", "budgeted_top_k", "mmr"}
    assert len(sels) == 7 * 4 * 2  # test items x arms x budgets


def test_selection_is_deterministic(tmp_path, small_config, demo_path, pools_file, context_run):
    out = tmp_path / "again"
    run_cli(
        "run",
        "--config",
        small_config,
        "--dataset",
        demo_path,
        "--split",
        "test",
        "--pools",
        pools_file,
        "--output",
        out,
        "--no-analyze",
    )
    strip = lambda p: [(r["key"], r["selected"], r["context_tokens"]) for r in art.read_jsonl(p)]  # noqa: E731
    assert strip(only_run(out) / "selections.jsonl") == strip(context_run / "selections.jsonl")


def test_context_only_metrics_are_unavailable_not_estimated(context_run):
    rows = list(art.read_jsonl(context_run / "metrics.jsonl"))
    r = rows[0]["metrics"]
    assert r["answer_correctness"]["value"] is None and "not run" in r["answer_correctness"]["reason"]
    assert r["citation_precision"]["value"] is None
    unans = [x for x in rows if not x["answerable"]]
    assert unans and all(x["metrics"]["evidence_recall"]["value"] is None for x in unans)


def test_report_is_honest_about_demo_data(context_run):
    report = (context_run / "report.md").read_text()
    assert "DEMO DATASET" in report
    assert "proved" not in report.lower().replace("never *prove*", "")
    stats = art.read_json(context_run / "statistics.json")
    for d in stats["decision"].values():
        assert not d["admissible_for_claims"]
        assert any("demo" in r for r in d["not_admissible_because"])
    names = {r["metric"] for r in stats["confirmatory"]}
    assert names == {"evidence_recall", "citation_precision", "answer_correctness", "redundancy", "utility_per_token"}
    assert all(
        r["n"] == 0 for r in stats["confirmatory"] if r["metric"] in ("citation_precision", "answer_correctness")
    )


def test_reevaluate_reproduces_metrics(context_run):
    before = (context_run / "metrics.jsonl").read_text()
    assert run_cli("reevaluate", context_run, "--no-analyze") == 0
    assert (context_run / "metrics.jsonl").read_text() == before


def test_interrupted_run_resumes(tmp_path, small_config, demo_path, pools_file, context_run):
    out = tmp_path / "resume"
    run_cli(
        "run",
        "--config",
        small_config,
        "--dataset",
        demo_path,
        "--split",
        "test",
        "--pools",
        pools_file,
        "--output",
        out,
        "--no-analyze",
    )
    rd = only_run(out)
    lines = (rd / "selections.jsonl").read_text().splitlines(keepends=True)
    (rd / "selections.jsonl").write_text("".join(lines[:10]) + lines[10][:25])  # crash mid-line
    (rd / "metrics.jsonl").unlink()
    assert (
        run_cli(
            "run",
            "--config",
            small_config,
            "--dataset",
            demo_path,
            "--split",
            "test",
            "--pools",
            pools_file,
            "--output",
            out,
            "--resume",
            rd,
            "--no-analyze",
        )
        == 0
    )
    recs = list(art.read_jsonl(rd / "selections.jsonl"))
    assert len(recs) == len({r["key"] for r in recs}) == 56
    a = sorted((r["key"], r["selected"]) for r in recs)
    b = sorted((r["key"], r["selected"]) for r in art.read_jsonl(context_run / "selections.jsonl"))
    assert a == b
    assert art.read_json(rd / "manifest.json")["resumed_at"]


def test_resume_refuses_a_changed_config(tmp_path, small_config, demo_path, pools_file, context_run):
    raw = json.loads(small_config.read_text())
    raw["seed"] = 1
    small_config.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="config changed"):
        run_cli(
            "run",
            "--config",
            small_config,
            "--dataset",
            demo_path,
            "--split",
            "test",
            "--pools",
            pools_file,
            "--resume",
            context_run,
        )


def test_tampered_pool_is_rejected(tmp_path, pools_file):
    recs = list(art.read_jsonl(pools_file))
    recs[0]["candidates"][0]["relevance"] = 0.99
    bad = tmp_path / "bad.jsonl"
    art.write_jsonl(bad, recs)
    with pytest.raises(ValueError, match="hash mismatch"):
        runner.load_pools(bad)


def test_missing_pool_is_logged_not_hidden(tmp_path, small_config, demo_path, pools_file):
    recs = [r for r in art.read_jsonl(pools_file) if r["item_id"] != "demo-res-1"]
    partial = tmp_path / "partial.jsonl"
    art.write_jsonl(partial, recs)
    out = tmp_path / "o"
    run_cli(
        "run",
        "--config",
        small_config,
        "--dataset",
        demo_path,
        "--split",
        "test",
        "--pools",
        partial,
        "--output",
        out,
        "--no-analyze",
    )
    errs = list(art.read_jsonl(only_run(out) / "errors.jsonl"))
    assert any(e.get("item_id") == "demo-res-1" for e in errs)


def test_budget_smaller_than_any_chunk_and_empty_pool(tmp_path, small_config, demo_path, pools_file):
    raw = json.loads(small_config.read_text())
    raw["budgets"], raw["main_budget"] = [5], 5
    cfg = tmp_path / "tiny.json"
    cfg.write_text(json.dumps(raw))
    recs = list(art.read_jsonl(pools_file))
    recs[0]["candidates"] = []
    recs[0]["pool_hash"] = ""
    pools = tmp_path / "p.jsonl"
    art.write_jsonl(pools, recs)
    out = tmp_path / "o"
    assert (
        run_cli("run", "--config", cfg, "--dataset", demo_path, "--split", "dev", "--pools", pools, "--output", out)
        == 0
    )
    rd = only_run(out)
    assert all(s["selected"] == [] for s in art.read_jsonl(rd / "selections.jsonl"))
    rows = [r for r in art.read_jsonl(rd / "metrics.jsonl") if r["answerable"]]
    assert all(r["metrics"]["evidence_recall"]["value"] == 0.0 for r in rows)


def test_sensitivity_refuses_test_split(demo_path, pools_file):
    with pytest.raises(SystemExit, match="dev split only"):
        run_cli("sensitivity", "--dataset", demo_path, "--split", "test", "--pools", pools_file)


def test_full_evaluation_without_api_key_fails_clearly(demo_path, pools_file, tmp_path):
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        run_cli(
            "run",
            "--config",
            Path(__file__).parents[1] / "configs" / "main.json",
            "--dataset",
            demo_path,
            "--evaluation",
            "full",
            "--pools",
            pools_file,
            "--output",
            tmp_path,
        )


# ----------------------------------------------------------------------------- with a fake LLM
class ScriptedLLM:
    """Answers with the first two sources cited; judge role returns a fixed verdict; can fail on demand."""

    def __init__(self, role: str, fail_first: int = 0) -> None:
        self.role, self.fail_left, self.calls = role, fail_first, 0

    async def generate(self, system: str, user: str) -> LLMResponse:
        self.calls += 1
        if self.fail_left:
            self.fail_left -= 1
            raise TimeoutError("simulated provider timeout")
        if self.role == "judge":
            ids = [
                line.split(":")[0].strip("- ").strip()
                for line in user.split("Reference claims:\n")[1].split("\n\n")[0].splitlines()
            ]
            text = json.dumps(
                {
                    "correctness": 4,
                    "completeness": 3,
                    "faithfulness": 5,
                    "relevance": 5,
                    "claims": [{"id": i, "stated": "partial"} for i in ids],
                    "statements": [{"text": "s", "citations": [1], "supported": "yes"}],
                    "rationale": "ok",
                }
            )
            return LLMResponse(text=text, model="fake-judge", input_tokens=300, output_tokens=80, stop_reason="end")
        return LLMResponse(
            text="The answer is supported [1] and [2].",
            model="fake-gen",
            input_tokens=500,
            output_tokens=30,
            stop_reason="end",
        )


@pytest.fixture
def full_config(tmp_path, small_config) -> Path:
    raw = json.loads(small_config.read_text())
    raw["generation"]["enabled"] = True
    raw["judge"]["enabled"] = True
    raw["judge"]["repeats"] = 2
    raw["generation"]["input_price_per_mtok"] = 1.0
    raw["generation"]["output_price_per_mtok"] = 2.0
    p = tmp_path / "full.json"
    p.write_text(json.dumps(raw))
    return p


@pytest.fixture
def fake_llm(monkeypatch):
    made: dict[str, ScriptedLLM] = {}

    def factory(cfg, role):
        made.setdefault(
            role, ScriptedLLM(role, fail_first=3 if role == "generation" and "generation" not in made else 0)
        )
        return made[role]

    monkeypatch.setattr("experiments.lib.llm.make_provider", factory)
    monkeypatch.setattr("experiments.lib.runner.make_provider", factory)
    return made


def test_full_run_with_llm_errors_judge_and_resume(tmp_path, full_config, demo_path, pools_file, fake_llm):
    out = tmp_path / "full"
    assert (
        run_cli(
            "run",
            "--config",
            full_config,
            "--dataset",
            demo_path,
            "--split",
            "dev",
            "--evaluation",
            "full",
            "--pools",
            pools_file,
            "--output",
            out,
        )
        == 0
    )
    rd = only_run(out)
    errs = list(art.read_jsonl(rd / "errors.jsonl"))
    assert sum(e["stage"] == "generation" for e in errs) == 3
    answers = {r["key"]: r for r in art.read_jsonl(rd / "answers.jsonl")}
    assert sum(a.get("answer") is None for a in answers.values()) == 3
    judg = list(art.read_jsonl(rd / "judgments.jsonl"))
    assert judg and all("prompt" in j and "raw" in j for j in judg)
    assert all("sa_bcrag" not in j["prompt"] and "mmr" not in j["prompt"] for j in judg)  # blinded
    rows = list(art.read_jsonl(rd / "metrics.jsonl"))
    ok = [r for r in rows if r["answerable"] and r["metrics"]["answer_correctness"]["value"] is not None]
    assert ok and all(r["metrics"]["answer_correctness"]["value"] == 0.75 for r in ok)
    assert any(r["metrics"]["estimated_cost_usd"]["value"] for r in rows)
    stats = art.read_json(rd / "statistics.json")
    assert stats["judge_stability"]["available"] and stats["judge_stability"]["correctness"]["exact_agreement"] == 1

    # resume retries only the failed generations
    gen = fake_llm["generation"]
    calls_before = gen.calls
    assert (
        run_cli(
            "run",
            "--config",
            full_config,
            "--dataset",
            demo_path,
            "--split",
            "dev",
            "--evaluation",
            "full",
            "--pools",
            pools_file,
            "--resume",
            rd,
            "--no-analyze",
        )
        == 0
    )
    assert gen.calls - calls_before == 3
    latest = {}
    for r in art.read_jsonl(rd / "answers.jsonl"):
        latest[r["key"]] = r
    assert all(a.get("answer") for a in latest.values())


def test_manual_evaluation_roundtrip(tmp_path, full_config, demo_path, pools_file, fake_llm):
    import csv

    out = tmp_path / "m"
    run_cli(
        "run",
        "--config",
        full_config,
        "--dataset",
        demo_path,
        "--split",
        "dev",
        "--evaluation",
        "full",
        "--pools",
        pools_file,
        "--output",
        out,
        "--no-analyze",
    )
    rd = only_run(out)
    sheet = tmp_path / "manual.csv"
    assert run_cli("export-manual", rd, "--out", sheet, "--sample", "4") == 0
    rows = list(csv.DictReader(sheet.open()))
    assert len(rows) == 4 and "arm" not in rows[0] and "sa_bcrag" not in sheet.read_text()
    for r in rows:
        r["correctness_1_5"] = "5"
    with sheet.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert run_cli("import-manual", rd, sheet, "--rater", "r1") == 0
    run_cli("reevaluate", rd, "--no-analyze")
    vals = [r["metrics"]["human_correctness"]["value"] for r in art.read_jsonl(rd / "metrics.jsonl")]
    assert vals.count(1.0) == 4


def test_compare_runs(tmp_path, context_run, small_config, demo_path, pools_file):
    out = tmp_path / "b"
    run_cli(
        "run",
        "--config",
        small_config,
        "--dataset",
        demo_path,
        "--split",
        "test",
        "--pools",
        pools_file,
        "--output",
        out,
        "--no-analyze",
    )
    res_path = tmp_path / "cmp.json"
    assert run_cli("compare-runs", context_run, only_run(out), "--out", res_path) == 0
    res = json.loads(res_path.read_text())
    assert res["pools_identical"]
    er = [c for c in res["comparisons"] if c["metric"] == "evidence_recall"]
    assert er and all(c["paired"]["mean_diff"] == 0 for c in er)
