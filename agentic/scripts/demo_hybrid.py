"""Exercise the whole linked search pipeline using five fictional PDFs only."""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from app.extraction.batch import ingest
from app.extraction.pdf_loader import read_pdf
from app.rag.criteria import ClarificationNeeded, parse_criteria
from app.rag.embeddings import Encoder
from app.rag.hybrid import search_by_criteria, search_cvs, sync_linked
from app.rag.vector_store import VectorStore
from scripts.index_cvs import snapshot


def sample_documents():
    return {
        "A": ["Experience\nDeveloped dashboards for a bank.",
              "Experience\nAutomated financial reporting using Power BI and SQL."],
        "B": ["Training\nPower BI course for financial analysts."],
        "C": ["Skills: PowerBI, Excel"],
        "D": ["Projets universitaires\nCréation de tableaux de bord avec Power BI."],
        "restricted": ["Experience\nBuilt banking dashboards with Power BI and SQL for a bank."],
    }


def samples(folder: Path):
    documents = sample_documents()
    paths = []
    mapping = folder / "links.csv"
    cache = folder / "cache.sqlite3"
    with mapping.open("w", encoding="utf-8") as stream:
        stream.write("document_sha256,application_id,document_id\n")
        for key, pages in documents.items():
            pdf = folder / f"{key}.pdf"
            with pymupdf.open() as document:
                for text in pages:
                    document.new_page().insert_text((40, 50), text)
                # Stable PDF bytes keep tied passage rankings reproducible across benchmark runs.
                document.save(pdf, no_new_id=True)
            paths.append(pdf)
            digest, _ = read_pdf(pdf)
            stream.write(f"{digest},{key},demo-{key}\n")
    ingest(paths, cache)
    entries, _ = snapshot(paths, cache, mapping)
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", default="Who used Power BI on banking projects?")
    parser.add_argument("--skill", action="append", help="Professional skill to check. Repeat for more.")
    parser.add_argument("--criteria-only", action="store_true", help="Show the interpretation and stop")
    args = parser.parse_args()
    if args.criteria_only and args.skill:
        parser.error("--criteria-only interprets the question. Omit explicit --skill overrides.")
    if not args.skill:
        try:
            criteria = parse_criteria(args.query)
        except ClarificationNeeded as exc:
            parser.error(str(exc))
        print(json.dumps(asdict(criteria), ensure_ascii=False, indent=2))
        if criteria.overall_minimum_months:
            print("Overall experience needs manual verification. It will not affect the results.")
        if args.criteria_only:
            return
    model = Encoder()
    with TemporaryDirectory() as temp, closing(VectorStore(Path(temp) / "chroma", linked=True)) as store:
        folder = Path(temp)
        index = folder / "linked.sqlite3"
        sync_linked(index, samples(folder), store, model)
        options = dict(authorized_ids={"A", "B", "C", "D"}, store=store, encoder=model, path=index)
        if args.skill:
            matches = search_cvs(args.query, skills=args.skill, **options)
        else:
            matches = search_by_criteria(criteria, **options)
        print("Fictional applications | Professional skill evidence | Review only")
        for match in matches:
            print(f"\nApplication {match.application_id}")
            p = match.passage
            print(f"  Top passage | {p.document_id} | p{p.page}-l{p.line_start}: {p.excerpt}")
            for check in match.checks:
                print(f"  {check.skill} ({check.category or 'unspecified'}): {check.status}")
                if check.minimum_months:
                    months = check.evidence.duration_months if check.evidence else None
                    print(f"    Months required: {check.minimum_months}, cited: {months if months is not None else 'unknown'}")
                if item := check.evidence:
                    print(f"    {item.evidence_type} | {check.document_id} | {item.chunk_id}")
                    print(f'    "{item.quotation}"')


if __name__ == "__main__":
    main()
