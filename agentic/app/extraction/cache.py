"""Private, local-only profile cache. Never use the cache as an access-control list."""
import json
import sqlite3
from contextlib import contextmanager
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from pydantic import Field, ValidationError

from app.schemas.candidate import CandidateProfile, Record, Text

HERE = Path(__file__).resolve().parent


class Draft(Record):
    document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    document_language: Text
    profile: CandidateProfile = Field(repr=False)

    def encode(self) -> str:
        return self.model_dump_json(exclude={"profile": {"contact"}})


def extraction_version() -> str:
    """Invalidate results when rules, schema or extraction dependencies change."""
    digest = sha256(b"local-rules-v1")
    sources = ["cleaner", "dates", "evidence", "pdf_loader", "pipeline", "profile", "sections"]
    for file in [*(HERE / f"{name}.py" for name in sources), HERE.parent / "schemas/candidate.py"]:
        digest.update(file.read_bytes().replace(b"\r\n", b"\n"))
    for package in ("pymupdf", "langdetect", "pydantic"):
        digest.update(version(package).encode())
    digest.update(json.dumps(Draft.model_json_schema(), sort_keys=True).encode())
    return digest.hexdigest()


@contextmanager
def open_cache(path: Path, *, dry_run: bool):
    if dry_run:
        if not path.exists():
            yield None
            return
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
    try:
        if not dry_run:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS drafts (
                    digest TEXT NOT NULL, version TEXT NOT NULL, payload TEXT NOT NULL,
                    checksum TEXT NOT NULL, PRIMARY KEY (digest, version)
                );
                CREATE TABLE IF NOT EXISTS batches (
                    id TEXT PRIMARY KEY, version TEXT NOT NULL, total INTEGER NOT NULL,
                    started TEXT DEFAULT CURRENT_TIMESTAMP, finished TEXT
                );
                CREATE TABLE IF NOT EXISTS items (
                    batch_id TEXT NOT NULL, file_number INTEGER NOT NULL, digest TEXT,
                    status TEXT NOT NULL, error TEXT, PRIMARY KEY (batch_id, file_number)
                );
            """)
        yield db
    finally:
        db.close()


def lookup(db: sqlite3.Connection | None, digest: str, revision: str) -> Draft | None:
    if db is None:
        return None
    row = db.execute("SELECT payload, checksum FROM drafts WHERE digest=? AND version=?",
                     (digest, revision)).fetchone()
    if row is None or sha256(row[0].encode()).hexdigest() != row[1]:
        return None
    try:
        draft = Draft.model_validate_json(row[0])
    except ValidationError:
        return None
    if draft.document_sha256 != digest or draft.profile.contact is not None:
        return None
    return draft


def save(db: sqlite3.Connection, draft: Draft, revision: str) -> None:
    payload = draft.encode()
    db.execute("INSERT OR REPLACE INTO drafts VALUES (?, ?, ?, ?)",
               (draft.document_sha256, revision, payload, sha256(payload.encode()).hexdigest()))
