"""Read-only CV review. Optional model calls send anonymous context cues only."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

import pymupdf
from dotenv import load_dotenv
from groq import Groq

from app.core.gateway import Gateway, GatewayError
from app.extraction.pdf_loader import read_pdf
from app.extraction.pipeline import parse
from app.extraction.profile import extract_profile
from app.extraction.review import ReviewSession, gateway_reviewer, groq_reviewer

CVS = Path(__file__).resolve().parents[1] / "cvs"
FIELDS = ("education", "experiences", "projects", "skills", "technologies",
          "certifications", "languages", "skill_evidence")


def review(paths: list[Path], preview: int | None = None, *, session: ReviewSession | None = None) -> dict:
    session = session or ReviewSession()
    counts = Counter(dict.fromkeys(FIELDS, 0))
    flags = Counter()
    evidence = Counter()
    issues = []
    report = {"documents": len(paths), "parsed": 0, "profiles_with_entries": counts,
              "evidence_items_by_type": evidence, "review": session.counts,
              "quality_flags": flags, "failures": issues}
    for number, path in enumerate(paths, 1):
        if preview is not None and number != preview:
            continue
        try:
            _, data = read_pdf(path)
            doc = parse(data)
            session.events.clear()
            profile = extract_profile(doc, review=session)
        except (OSError, ValueError, RuntimeError, pymupdf.FileDataError) as error:
            issues.append({"file_number": number, "error": type(error).__name__})
            continue
        report["parsed"] += 1
        if preview is not None:
            # A private terminal preview, not a backend import payload.
            return {"file_number": number, "document_language": doc.language,
                    "review": session.counts, "ambiguous_passages": session.events,
                    "profile": profile.model_dump(exclude={"contact"})}
        if session.events:
            report.setdefault("files_with_conflicts", []).append(number)
        for field in FIELDS:
            if getattr(profile, field):
                counts[field] += 1
        flags.update(profile.quality_flags)
        evidence.update(item.evidence_type for item in profile.skill_evidence)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--limit", type=int, help="Review the first N files in sorted order")
    options.add_argument("--preview", type=int, help="Show one private draft by 1-based file number")
    providers = parser.add_mutually_exclusive_group()
    providers.add_argument("--groq", action="store_true", help="Review conflicting cues with Groq")
    providers.add_argument("--gateway", action="store_true", help="Review conflicting cues with the ETIC gateway")
    parser.add_argument("--max-calls", type=int, default=3, help="Maximum model requests for this entire run")
    parser.add_argument("--prompt-version", type=int, help="Override evidence_extraction for this run")
    args = parser.parse_args()
    if args.prompt_version is not None and not (args.gateway or args.groq):
        parser.error("--prompt-version requires --gateway or --groq")
    paths = sorted(CVS.glob("*.pdf"))
    if not paths:
        parser.error("No PDFs found in agentic/cvs")
    if args.limit is not None and args.limit < 1:
        parser.error("Limit must be positive")
    if args.preview is not None and not 1 <= args.preview <= len(paths):
        parser.error(f"Choose a file number between 1 and {len(paths)}")
    if (args.groq or args.gateway) and args.max_calls < 1:
        parser.error("--max-calls must be positive")
    if args.gateway:
        try:
            session = ReviewSession(gateway_reviewer(Gateway(), version=args.prompt_version), args.max_calls)
        except GatewayError as exc:
            parser.error(str(exc))
        report = review(paths[:args.limit], args.preview, session=session)
    elif args.groq:
        load_dotenv(CVS.parent / ".env")
        if not os.getenv("GROQ_API_KEY"):
            parser.error("Set GROQ_API_KEY in agentic/.env or omit --groq for local review")
        model = os.getenv("GROQ_MODEL") or "openai/gpt-oss-20b"
        with Groq(max_retries=0, timeout=15.0) as client:
            session = ReviewSession(groq_reviewer(client, model, version=args.prompt_version), args.max_calls)
            report = review(paths[:args.limit], args.preview, session=session)
    else:
        report = review(paths[:args.limit], args.preview)
    if args.gateway or args.groq:
        report.update(run_id=session.ask.llm.run_id, prompt_name=session.ask.prompt.name,
                      prompt_version=session.ask.prompt.version)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    model_errors = {"authentication", "quota", "rate_limit", "connection", "timeout",
                    "http_error", "invalid_response", "incomplete", "invalid_reply", "unavailable"}
    return int(bool(report.get("failures") or model_errors.intersection(report["review"])))


if __name__ == "__main__":
    raise SystemExit(main())
