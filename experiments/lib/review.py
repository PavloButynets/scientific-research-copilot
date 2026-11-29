"""Human review of a drafted dataset: export a review sheet, apply the reviewer's decisions.

The sheet (CSV, opens in Excel/LibreOffice/Google Sheets) has one row per item with the question, reference
answer and every evidence quote with its page. The reviewer fills ``decision`` with ``ok`` (keep, mark
reviewed), ``drop`` (remove the item) or leaves it empty (not reviewed yet), and may correct
``question``/``reference_answer``/``short_answer`` in place. Evidence and claims are not edited in the
sheet; items whose evidence is wrong should be dropped or fixed in the JSON.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from experiments.lib.dataset import ResearchDataset

FIELDS = [
    "id", "split", "question_type", "difficulty", "scope", "documents", "question", "reference_answer",
    "short_answer", "evidence", "claims", "decision", "reviewer_comment",
]  # fmt: skip
EDITABLE = ("question", "reference_answer", "short_answer")


def export_review(ds: ResearchDataset, out: Path) -> int:
    titles = {d.doc_key: d.title for d in ds.corpus}
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for it in ds.items:
            w.writerow(
                {
                    "id": it.id,
                    "split": it.split.value,
                    "question_type": it.question_type.value,
                    "difficulty": it.difficulty.value,
                    "scope": it.scope.value,
                    "documents": "; ".join(f"{d} ({titles[d]})" for d in it.required_documents),
                    "question": it.question,
                    "reference_answer": it.reference_answer or "(unanswerable)",
                    "short_answer": it.short_answer or "",
                    "evidence": "\n".join(f'[{e.id}] {e.doc_key} p.{e.page}: "{e.quote}"' for e in it.evidence),
                    "claims": "\n".join(f"[{c.id}] {c.text} <- {', '.join(c.supporting_evidence)}" for c in it.claims),
                    "decision": "ok" if it.annotation.reviewed else "",
                    "reviewer_comment": "",
                }
            )
    return len(ds.items)


def apply_review(raw: dict[str, Any], sheet: Path, reviewer: str) -> tuple[dict[str, Any], dict[str, int]]:
    """Return the updated raw dataset and counts. Unknown ids or decisions raise ``ValueError``."""
    rows = {r["id"]: r for r in csv.DictReader(sheet.open(encoding="utf-8"))}
    known = {it["id"] for it in raw["items"]}
    unknown = sorted(set(rows) - known)
    if unknown:
        raise ValueError(f"sheet has unknown item ids: {unknown[:5]}")
    out = json.loads(json.dumps(raw))
    kept, counts = [], {"ok": 0, "drop": 0, "pending": 0, "edited": 0}
    for it in out["items"]:
        r = rows.get(it["id"])
        decision = (r or {}).get("decision", "").strip().lower()
        if decision not in ("", "ok", "drop"):
            raise ValueError(f"{it['id']}: decision must be ok, drop or empty, got {decision!r}")
        if decision == "drop":
            counts["drop"] += 1
            continue
        if r:
            for k in EDITABLE:
                new = (r.get(k) or "").strip()
                old = it.get(k) or ""
                if k == "reference_answer" and new == "(unanswerable)":
                    continue
                if new != old and (new or old):
                    it[k] = new or None
                    counts["edited"] += 1
        if decision == "ok":
            ann = it["annotation"]
            ann["reviewed"] = True
            if reviewer not in ann["annotators"]:
                ann["annotators"] = [*ann["annotators"], reviewer]
            comment = (r or {}).get("reviewer_comment")
            if comment:
                ann["notes"] = comment
            counts["ok"] += 1
        else:
            counts["pending"] += 1
        kept.append(it)
    out["items"] = kept
    ResearchDataset.model_validate(out)  # edits must keep the dataset valid
    return out, counts
