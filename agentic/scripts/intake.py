"""Local ingestion, migration, watch mode and offline rebuild."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import time

from dotenv import load_dotenv
import httpx

from app.config import PIPELINE
from app.core.gateway import Gateway
from app.extraction.exports import Link, read_links
from app.extraction.pdf_loader import read_pdf
from app.ingestion.service import ROOT, Intake
from app.ingestion.triggers import Triggers, create_app
from app.llm import LLM
from app.rag.embeddings import Encoder


def manifest(folder, version):
    files = [{"filename": path.name, "sha256": read_pdf(path)[0]} for path in sorted(folder.glob("*.pdf"))]
    target = ROOT / "data" / f"dataset.v{version}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(dict(version=version, files=files), sort_keys=True, indent=2)
    if target.exists():
        if target.read_text(encoding="utf-8") != text:
            raise ValueError("Published manifest differs. Choose a new version.")
    else:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(text)
    print(f"{target.name} | {len(files)} files")


def migrate(service, inbox):
    """Re-extract active older versions without changing a document's scope."""
    with closing(service.connect()) as db:
        rows = db.execute("""SELECT p.*, a.application, a.document FROM cv_profiles p
                             JOIN active a ON a.profile_id=p.id""").fetchall()
    target = tuple(map(int, service.schema.split(".")))
    stale = {}
    for row in rows:
        old = tuple(map(int, row["extraction_schema_version"].split(".")))
        prompt = row["prompt_version"]
        if old <= target and prompt <= service.prompt.version and (
                old < target or prompt < service.prompt.version):
            stale.setdefault(row["source_sha256"], []).append(row)
    for path in inbox.glob("*.pdf"):
        if path.is_symlink():
            continue
        try:
            digest = read_pdf(path)[0]
        except (OSError, ValueError):
            continue
        for row in list(stale.get(digest, [])):
            if row["model"] != "local-rules" and service.llm is None:
                continue
            link = Link(application_id=row["application"], document_id=row["document"],
                        document_sha256=digest) if row["application"] else None
            result = service.ingest_cv(path, link=link, expected=digest)
            print(json.dumps(result))
            if result["status"] != "failed":
                stale[digest].remove(row)
    return sum(map(len, stale.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["scan", "watch", "serve", "manifest", "migrate", "rebuild"])
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--chunk-version", default=PIPELINE.chunking_version)
    parser.add_argument("--linked", action="store_true")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--gateway-budget", type=int, default=0)
    args = parser.parse_args()
    if args.command == "manifest":
        return manifest(args.folder or ROOT / "cvs", args.version)
    load_dotenv(ROOT / ".env")
    inbox = args.folder or ROOT / "data" / "inbox"
    links = read_links(args.mapping) if args.mapping else {}
    llm = None
    if args.gateway_budget and args.command != "rebuild":
        gateway = Gateway()
        gateway.max_tokens = 2048
        llm = LLM(gateway)
    backend = None
    if args.mapping and os.getenv("IMPORT_API_URL") and args.command != "rebuild":
        url = httpx.URL(os.environ["IMPORT_API_URL"])
        if url.scheme != "https" and not (url.scheme == "http" and url.host in ("127.0.0.1","localhost")):
            parser.error("Use HTTPS or localhost for import")
        backend = httpx.Client(base_url=url, headers={"X-API-Key": os.environ["IMPORT_API_KEY"]},
                               trust_env=False)
    service = Intake(Encoder(), llm=llm, backend=backend, budget=args.gateway_budget)
    triggers = Triggers(service, inbox, links)
    try:
        if args.command == "serve":
            import uvicorn
            uvicorn.run(create_app(triggers, os.environ["INGEST_SERVICE_KEY"]), host="127.0.0.1", port=8002)
        elif args.command == "rebuild":
            print(service.rebuild(linked=args.linked, version=args.chunk_version))
        elif args.command == "migrate":
            print("Unresolved old records:", migrate(service, inbox))
        else:
            while True:
                for row in triggers.scan():
                    print(json.dumps(row), flush=True)
                if args.command != "watch":
                    break
                time.sleep(5)
    finally:
        if backend:
            backend.close()


if __name__ == "__main__":
    main()
