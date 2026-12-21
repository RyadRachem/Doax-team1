"""Local-only ingestion. Run from agentic with python -m scripts.ingest_cvs."""
import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from app.extraction.batch import ingest
from app.extraction.exports import export_batch

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATABASE = DATA / "extraction.sqlite3"


def progress(current: int, total: int):
    if current % 50 == 0 or current == total:
        print(f"Checked {current}/{total} files", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="First N PDFs in the same order as --preview")
    parser.add_argument("--dry-run", action="store_true", help="Check hashes and cache without writing")
    parser.add_argument("--export", action="store_true", help="Export private drafts and status CSV")
    parser.add_argument("--mapping", type=Path, help="With --export, prepare import JSONL for mapped IDs")
    args = parser.parse_args()
    if args.dry_run and args.export:
        parser.error("Use --dry-run without --export")
    if args.mapping and (not args.export or not args.mapping.is_file()):
        parser.error("Use --mapping with --export and an existing application mapping CSV")
    if args.limit is not None and args.limit < 1:
        parser.error("Limit must be positive")
    paths = sorted((ROOT / "cvs").glob("*.pdf"))[:args.limit]
    if not paths:
        parser.error("No PDF files found under agentic/cvs")
    report = ingest(paths, DATABASE, dry_run=args.dry_run, progress=progress)
    if args.export:
        try:
            report["export"] = export_batch(DATABASE, report["batch_id"], DATA / "exports", args.mapping)
        except ValidationError:
            parser.error("Mapping or import data failed validation. No export published.")
        except ValueError as exc:
            parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
