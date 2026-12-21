"""Sequential, resumable CV ingestion with per-document commits."""
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

import pymupdf

from .cache import Draft, extraction_version, lookup, open_cache, save
from .pdf_loader import read_pdf
from .pipeline import parse
from .profile import extract_profile


def process(data: bytes, digest: str) -> Draft:
    doc = parse(data)
    if len(doc.blank_pages) == len(doc.raw_pages):
        raise ValueError("needs_ocr")
    # Only the deterministic mode is cached. Model-assisted previews are independent.
    profile = extract_profile(doc)
    profile.contact = None
    return Draft(document_sha256=digest, document_language=doc.language, profile=profile)


def ingest(paths: list[Path], database: Path, *, dry_run: bool = False,
           progress: Callable[[int, int], None] | None = None) -> dict:
    revision = extraction_version()
    batch_id = None if dry_run else uuid4().hex
    counts = Counter()
    failures = []
    seen = set()
    with open_cache(database, dry_run=dry_run) as db:
        if not dry_run:
            with db:
                db.execute("INSERT INTO batches(id, version, total) VALUES (?,?,?)",
                           (batch_id, revision, len(paths)))
        for index, path in enumerate(paths, 1):
            digest = draft = error = None
            try:
                digest, data = read_pdf(path)
                if digest in seen:
                    status = "duplicate"
                elif lookup(db, digest, revision) is not None:
                    status = "cached"
                elif dry_run:
                    status = "would_extract"
                else:
                    draft = process(data, digest)
                    status = "extracted"
                seen.add(digest)
            except (ValueError, OSError, RuntimeError, pymupdf.FileDataError) as exc:
                status = "failed"
                known = ("too_large", "invalid_extension", "invalid_header", "encrypted",
                         "empty_pdf", "needs_ocr")
                error = str(exc) if str(exc) in known else type(exc).__name__
                failures.append({"file_number": index, "error": error})
            if not dry_run:
                # A crash cannot leave a successful item without its matching result.
                with db:
                    if draft is not None:
                        save(db, draft, revision)
                    db.execute("INSERT INTO items VALUES (?,?,?,?,?)",
                               (batch_id, index, digest, status, error))
            counts[status] += 1
            if progress:
                progress(index, len(paths))
        if not dry_run:
            with db:
                db.execute("UPDATE batches SET finished=CURRENT_TIMESTAMP WHERE id=?", (batch_id,))
    return {"batch_id": batch_id, "files": len(paths), "counts": counts,
            "failures": failures, "dry_run": dry_run}
