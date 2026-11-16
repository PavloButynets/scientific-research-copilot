"""Builds small synthetic scientific PDFs for tests (clearly synthetic content)."""

import pymupdf as fitz

SECTIONS = [
    (
        "Abstract",
        "This synthetic test paper studies budget constrained context selection for retrieval "
        "augmented generation. We evaluate greedy selection on a toy corpus.",
    ),
    (
        "1. Introduction",
        "Large language models have limited context windows. Selecting evidence under a "
        "token budget is therefore an optimization problem. Prior work used top-k retrieval.",
    ),
    (
        "2. Methods",
        "We propose a greedy marginal utility per token optimizer. The method scores each chunk "
        "by relevance, evidence quality and section priors, and penalizes redundancy. We use a "
        "dataset of 120 questions and train no parameters.",
    ),
    (
        "3. Results",
        "The greedy optimizer achieved 81.5% evidence recall compared with 72.0% for the top-k "
        "baseline at a budget of 1000 tokens (p < 0.05). Redundancy decreased by 18%.",
    ),
    (
        "4. Limitations",
        "The evaluation uses a single small synthetic corpus. The section classifier relies "
        "on heading keywords and fails on unusual layouts. Results may not generalize.",
    ),
    ("References", "[1] Smith J, et al. 2019. Proceedings of ACL, vol. 3, pp. 1-9. doi:10.1/abc."),
]


def make_pdf(sections: list[tuple[str, str]] = SECTIONS, repeat: int = 3) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for heading, body in sections:
        if y > 650:
            page, y = doc.new_page(), 60
        page.insert_text((60, y), heading, fontsize=14, fontname="hebo")
        y += 24
        text = " ".join([body] * repeat)
        rect = fitz.Rect(60, y, 540, y + 400)
        page.insert_textbox(rect, text, fontsize=10, fontname="helv")
        lines = len(text) // 85 + 2
        y += lines * 13 + 20
    data = doc.tobytes()
    doc.close()
    return data
