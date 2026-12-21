from hashlib import sha256
from pathlib import Path

import pymupdf

MAX_BYTES = 10 * 1024 * 1024


def read_pdf(path: Path) -> tuple[str, bytes]:
    if path.suffix.lower() != ".pdf":
        raise ValueError("invalid_extension")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("too_large")
    if not data.startswith(b"%PDF-"):
        raise ValueError("invalid_header")
    return sha256(data).hexdigest(), data


def extract_pages(data: bytes) -> list[str]:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("encrypted")
        if not doc.page_count:
            raise ValueError("empty_pdf")
        return [page.get_text("text", sort=True) for page in doc]
