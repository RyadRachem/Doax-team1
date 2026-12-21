"""Synchronize the full private CV index. Only use a complete backend mapping."""
import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sys

from app.extraction.cache import extraction_version, lookup, open_cache
from app.extraction.cleaner import clean
from app.extraction.exports import read_links
from app.extraction.pdf_loader import extract_pages, read_pdf
from app.rag.chunker import MAX_CHARS, chunks
from app.rag.embeddings import Encoder
from app.rag.hybrid import sync_linked
from app.rag.vector_store import Entry, VectorStore
from scripts.ingest_cvs import DATABASE, DATA, ROOT


def passage_evidence(parts, profile, pages):
    """Only attach original lines present in a permitted, unsplit passage."""
    by_line = defaultdict(list)
    for item in profile.skill_evidence:
        by_line[item.chunk_id].append(item)
    lines = [page.splitlines() for page in pages]
    for part in parts:
        evidence = []
        included = set(part.text.splitlines())
        for number in range(part.start, part.end + 1):
            raw = lines[part.page - 1][number - 1].strip()
            original = clean(raw)
            # Inline headings such as "Skills: SQL" are removed from chunks.
            content = original.partition(":")[2].strip()
            if len(original) > MAX_CHARS or (original not in included and content not in included):
                continue
            for item in by_line.get(f"p{part.page}-l{number}", ()):
                if item.page == part.page and item.quotation == raw:
                    evidence.append(item)
        yield part, tuple(evidence)


def snapshot(paths: list[Path], database: Path, mapping: Path | None):
    links = read_links(mapping) if mapping is not None else None
    revision = extraction_version()
    seen = set()
    entries = []
    empty = []
    with open_cache(database, dry_run=True) as db:
        for number, path in enumerate(paths, 1):
            digest, data = read_pdf(path)
            if digest in seen or (links is not None and digest not in links):
                continue
            seen.add(digest)
            draft = lookup(db, digest, revision)
            if draft is None:
                raise ValueError(f"Run python -m scripts.ingest_cvs first (file {number})")
            pages = extract_pages(data)
            draft.profile.verify_quotes(pages)
            parts = list(chunks(digest, pages))
            if not parts:
                empty.append(number)
            language = draft.document_language
            if links is None:
                entries.extend(Entry(part, language) for part in parts)
            else:
                for part, evidence in passage_evidence(parts, draft.profile, pages):
                    for link in links[digest]:
                        entries.append(Entry(part, language, link.application_id, link.document_id, evidence))
    if links is not None and links.keys() - seen:
        raise ValueError("Unknown PDF in mapping. No changes made.")
    return entries, {"unique_pdfs": len(seen), "empty_files": empty}


def progress(done, total):
    if done % 256 == 0 or done == total:
        print(f"Indexed {done}/{total} distinct passages", file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-mapping", type=Path, help="Replace linked snapshot from authoritative CSV")
    parser.add_argument("--dry-run", action="store_true", help="Validate sources without loading the model or writing")
    args = parser.parse_args()
    paths = sorted((ROOT / "cvs").glob("*.pdf"))
    if not paths:
        parser.error("No PDFs found")
    linked = args.full_mapping is not None
    entries, report = snapshot(paths, DATABASE, args.full_mapping)
    report.update(scope="linked" if linked else "staging", passages=len(entries))
    if not args.dry_run:
        encoder = Encoder()
        with closing(VectorStore(DATA / "chroma", linked=linked)) as store:
            if linked:
                report.update(sync_linked(DATA / (store.collection.name + ".sqlite3"), entries, store, encoder, progress))
            else:
                report.update(store.sync(entries, encoder, progress))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
