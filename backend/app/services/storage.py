"""Candidate document storage on local disk.

Files are stored under STORAGE_DIR with a random key (never the uploaded name), checked by their
first bytes rather than by the declared content type, and only ever read back through an
authorised endpoint. The SHA-256 of the exact bytes is kept so the CV import can prove which file
it extracted.
"""

import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError

# content type -> (extension, check on the first bytes)
_SIGNATURES = {
    "application/pdf": (".pdf", lambda b: b.startswith(b"%PDF-")),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
        ".docx",
        lambda b: b.startswith(b"PK\x03\x04"),
    ),
    "image/png": (".png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/jpeg": (".jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
}
ALLOWED_TYPES = tuple(_SIGNATURES)
# A CV must be a document the extraction pipeline can read.
CV_TYPES = (
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
)


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    sha256: str
    size_bytes: int
    content_type: str


def _root() -> Path:
    return Path(get_settings().storage_dir).resolve()


def detect_type(data: bytes) -> str | None:
    head = data[:16]
    return next((ct for ct, (_ext, ok) in _SIGNATURES.items() if ok(head)), None)


def clean_filename(name: str | None) -> str | None:
    """Keeps only the last path part, without control characters, for display and download."""
    if not name:
        return None
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '"<>|:*?')
    return base.strip()[:255] or None


def save(data: bytes, *, doc_type: str) -> StoredFile:
    if not data:
        raise AppError(
            422, "validation_error", "Invalid request", [{"path": "file", "code": "empty_file"}]
        )
    content_type = detect_type(data)
    if content_type is None:
        raise AppError(
            415,
            "unsupported_file_type",
            "Accepted files: PDF, DOCX, PNG, JPEG",
            [{"accepted": list(ALLOWED_TYPES)}],
        )
    if doc_type == "cv" and content_type not in CV_TYPES:
        raise AppError(
            415,
            "unsupported_file_type",
            "A CV must be a PDF or DOCX file",
            [{"accepted": CV_TYPES}],
        )
    ext = _SIGNATURES[content_type][0]
    now = datetime.now(UTC)
    key = f"{now:%Y/%m}/{secrets.token_hex(16)}{ext}"
    path = _root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return StoredFile(
        storage_key=key,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        content_type=content_type,
    )


def path_for(storage_key: str) -> Path:
    """Absolute path of a stored file; refuses anything outside the storage root."""
    root = _root()
    path = (root / storage_key).resolve()
    if root not in path.parents or not path.is_file():
        raise AppError(404, "not_found", "File not found")
    return path


def delete_quietly(storage_key: str) -> None:
    """Used when the database write that references a new file fails."""
    try:
        path = (_root() / storage_key).resolve()
        if _root() in path.parents:
            path.unlink(missing_ok=True)
    except OSError:
        pass
