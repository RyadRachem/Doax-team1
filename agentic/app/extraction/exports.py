"""Export one completed run only. No API calls or invented candidate IDs."""
import csv
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import Field

from app.schemas.candidate import CandidateImport, Record, Text
from .cache import lookup, open_cache


class Link(Record):
    application_id: Text
    document_id: Text
    document_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def read_links(path: Path) -> dict[str, list[Link]]:
    links = defaultdict(list)
    pairs = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if sorted(reader.fieldnames or []) != sorted(Link.model_fields):
            raise ValueError("Check the mapping CSV column names")
        for row in reader:
            link = Link.model_validate(row)
            key = (link.application_id, link.document_id)
            if key in pairs:
                raise ValueError("Duplicate application/document pair")
            pairs.add(key)
            links[link.document_sha256].append(link)
    if not links:
        raise ValueError("No application mappings supplied")
    return links


def export_batch(database: Path, batch_id: str, directory: Path,
                 mapping: Path | None = None) -> dict:
    """Publish files together after all records and optional links validate."""
    links = read_links(mapping) if mapping else {}
    directory.mkdir(parents=True, exist_ok=True)
    written = linked = 0
    with open_cache(database, dry_run=True) as db, TemporaryDirectory(dir=directory) as temp:
        batch = db.execute("SELECT version FROM batches WHERE id=? AND finished IS NOT NULL",
                           (batch_id,)).fetchone()
        if not batch:
            raise ValueError("A completed batch is required")
        stage = Path(temp) / batch_id
        stage.mkdir()
        with (stage / "profiles.jsonl").open("w", encoding="utf-8") as profiles, \
             (stage / "summary.csv").open("w", encoding="utf-8", newline="") as summary:
            csv_out = csv.writer(summary)
            csv_out.writerow(["file_number", "document_sha256", "status", "error", "language",
                              "skills", "experiences", "evidence_items", "quality_flags"])
            rows = db.execute("SELECT file_number, digest, status, error FROM items "
                              "WHERE batch_id=? ORDER BY file_number", (batch_id,))
            for number, digest, status, error in rows:
                row = [number, digest, status, error]
                if status in ("failed", "duplicate"):
                    csv_out.writerow(row + [""] * 5)
                    continue
                draft = lookup(db, digest, batch[0])
                if draft is None:
                    raise ValueError("Invalid cache entry. Rerun ingestion.")
                p = draft.profile
                profiles.write(draft.encode() + "\n")
                written += 1
                csv_out.writerow(row + [draft.document_language, len(p.skills), len(p.experiences),
                                        len(p.skill_evidence), "|".join(p.quality_flags)])
                for link in links.pop(digest, []):
                    request = CandidateImport(schema_version="1.0", **link.model_dump(),
                                              document_language=draft.document_language, profile=p)
                    with (stage / "import.jsonl").open("a", encoding="utf-8") as out:
                        out.write(request.model_dump_json(exclude={"profile": {"contact"}}) + "\n")
                    linked += 1
        if links:
            raise ValueError("Mapping references a PDF outside this batch or a failed extraction")
        stage.rename(directory / batch_id)
    return {"folder": str(directory / batch_id), "profiles": written, "import_records": linked}
