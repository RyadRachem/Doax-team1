"""Index the demo CVs (seed_demo.py) into the live linked evidence index, for every stage.

The recruiter's sync (POST /cv-search/{id}/sync) indexes CVs during screening (stages 5-6), with the
recruiter's own token. The demo jobs seeded directly at stages 7-9 never went through screening, so their
CVs were never indexed and the evaluator's and assessors' "why not" (stage 7) had nothing to read.
This script runs the same pipeline (local extraction + local E5 embeddings, no model API) on those CVs,
downloading each one with the backend's service key (GET /api/internal/documents/{id}/content).
Nothing is pushed back to the backend; searches stay filtered by the backend's authorized ids.

Stop the agent first (the Chroma store is single-process), then restart it:
    .venv/Scripts/python scripts/index_demo_cvs.py <backend .env> <CV_SEARCH_ROOT> [backend url]
"""
import hashlib
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extraction.exports import Link  # noqa: E402
from app.rag.embeddings import Encoder  # noqa: E402
from app.rag.live_index import LiveCvIndex  # noqa: E402
from app.roles.backend import RoleBackend  # noqa: E402

QUERY = """SELECT a.public_id, d.public_id, d.sha256 FROM candidate_documents d
JOIN applications a ON a.id = d.application_id
WHERE d.public_id LIKE 'doc_seed_%' AND d.doc_type = 'cv' ORDER BY d.public_id"""


def service_key(env_file: Path) -> str:
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("INTERNAL_API_KEYS="):
            return line.split("=", 1)[1].strip().strip("'\"").split(",")[0].strip()
    raise SystemExit("INTERNAL_API_KEYS is not set in the backend .env")


def main() -> None:
    env_file, root = Path(sys.argv[1]), Path(sys.argv[2])
    base = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8000"
    rows = subprocess.run(["docker", "exec", "doxa-db-1", "psql", "-U", "doxa", "-d", "doxa", "-t", "-A",
                           "-F", "|", "-c", QUERY], capture_output=True, text=True, check=True).stdout
    docs = [line.split("|") for line in rows.splitlines() if line.count("|") == 2]
    index = LiveCvIndex(root, Encoder(), RoleBackend(base_url=base))
    counts = dict(indexed=0, unchanged=0, failed=0)
    try:
        with httpx.Client(base_url=base, headers={"X-API-Key": service_key(env_file)}, timeout=60) as http, \
                TemporaryDirectory() as folder:
            for app_id, doc_id, sha in docs:
                if index._known(app_id, doc_id, sha):
                    counts["unchanged"] += 1
                    continue
                response = http.get(f"/api/internal/documents/{doc_id}/content")
                if response.status_code != 200 or hashlib.sha256(response.content).hexdigest() != sha:
                    index._save(app_id, doc_id, sha, "failed", "download_failed")
                    counts["failed"] += 1
                    continue
                path = Path(folder) / f"{doc_id}.pdf"
                path.write_bytes(response.content)
                row = index.intake.ingest_cv(path, link=Link(application_id=app_id, document_id=doc_id,
                                                             document_sha256=sha))
                status = "failed" if row["status"] == "failed" else "indexed"
                index._save(app_id, doc_id, sha, status, None if status == "indexed" else "processing_failed")
                counts[status] += 1
    finally:
        index.close()
    print(f"{len(docs)} demo CV(s): {counts}")


if __name__ == "__main__":
    main()
