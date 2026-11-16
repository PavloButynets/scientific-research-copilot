"""Local file storage for uploaded / downloaded PDFs (content-addressed)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.config import get_settings

PDF_MAGIC = b"%PDF-"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_pdf(data: bytes) -> bool:
    return data[:1024].lstrip().startswith(PDF_MAGIC)


def save_pdf(data: bytes) -> tuple[str, str]:
    digest = sha256(data)
    root = Path(get_settings().storage_dir) / "pdfs" / digest[:2]
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{digest}.pdf"
    if not path.exists():
        path.write_bytes(data)
    return str(path), digest


def read_file(path: str) -> bytes:
    return Path(path).read_bytes()
