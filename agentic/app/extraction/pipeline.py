"""Read-only local audit. No candidate text, file names or hashes in reports."""
import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .cleaner import clean, language
from .pdf_loader import extract_pages, read_pdf
from .sections import Section, split_sections


@dataclass
class PrivateDocument:
    raw_pages: list[str] = field(repr=False)
    sections: list[Section] = field(repr=False)
    language: str
    blank_pages: list[int]


def parse(data: bytes) -> PrivateDocument:
    raw = extract_pages(data)
    pages = [clean(page) for page in raw]
    return PrivateDocument(raw, split_sections(raw), language("\n".join(pages)),
                           [i for i, page in enumerate(pages, 1) if not page])


def audit(paths: list[Path]) -> dict:
    seen = set()
    counts, languages, headings = Counter(), Counter(), Counter()
    issues = []
    for number, path in enumerate(paths, 1):
        try:
            digest, data = read_pdf(path)
            if digest in seen:
                counts["duplicates"] += 1
                continue
            doc = parse(data)
            seen.add(digest)
            counts["unique_parsed"] += 1
            counts["pages"] += len(doc.raw_pages)
            languages[doc.language] += 1
            kinds = {s.kind for s in doc.sections} - {"unclassified"}
            headings.update(sorted(kinds))
            if not kinds:
                counts["no_recognized_sections"] += 1
            if doc.blank_pages:
                issues.append({"file_number": number, "check_ocr": doc.blank_pages})
        except (ValueError, OSError, RuntimeError, pymupdf.FileDataError) as error:
            counts["failed"] += 1
            issues.append({"file_number": number, "error": type(error).__name__})
    return {"files": len(paths), "counts": counts, "languages": languages,
            "documents_by_section": headings, "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    folder = Path(__file__).resolve().parents[2] / "cvs"
    paths = sorted(folder.glob("*.pdf"))
    if not paths or (args.limit is not None and args.limit < 1):
        parser.error("Expected PDFs in agentic/cvs and a positive limit")
    report = audit(paths[:args.limit])
    print(json.dumps(report, indent=2))
    return int(bool(report["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
