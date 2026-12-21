"""Versioned offline experiments. Use python -m eval.runner --help."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if __package__ is None:
    sys.path.insert(0, str(ROOT))
DATABASE = ROOT / "data" / "experiments.sqlite3"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def provenance():
    repo = ROOT.parent
    def git(*args):
        return subprocess.check_output(["git", "-c", "safe.directory="+repo.as_posix(), *args],
                                       cwd=repo, text=True).strip()
    files = [p for name in ("app", "scripts", "eval") for p in (ROOT/name).rglob("*.py")]
    return dict(commit=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain")),
                source_hash=digest({p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files}))


def question_set(version):
    path = HERE / f"questions.v{version}.json"
    body = path.read_text(encoding="utf-8")
    pins = json.loads((HERE/"hashes.json").read_text())
    if sha256(body.encode()).hexdigest() != pins[path.name]:
        raise ValueError("Published questions changed")
    data = json.loads(body)
    if data["version"] != version or data["dataset"] != "scripts.demo_hybrid.samples":
        raise ValueError("Unexpected dataset or version")
    return data, pins[path.name]


def save(record, database=DATABASE, folder=HERE):
    database.parent.mkdir(parents=True, exist_ok=True)
    runs = folder/"runs"
    runs.mkdir(parents=True, exist_ok=True)
    body = json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False)
    path = runs/(record["date"].replace(":", "")+"_"+record["id"][:8]+".json")
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS experiments(
            id TEXT PRIMARY KEY, date TEXT, question_version INTEGER, note TEXT, record TEXT)""")
        db.execute("INSERT INTO experiments VALUES(?,?,?,?,?)",
                   (record["id"], record["date"], record["question_version"], record["note"], body))
        with path.open("x", encoding="utf-8") as file:
            file.write(body)
        report = folder/"results.md"
        with report.open("a", encoding="utf-8") as file:
            if not file.tell():
                file.write("# Synthetic benchmark results\n\nFive fictional applications, one restricted. "
                           "Fixture rows exercise comparison logic with simulated replies. "
                           "Precision uses five slots. Latency excludes indexing. See README.md for scope.\n\n"
                           "| UTC | Run | Commit (* dirty) | Change | Questions | Model | P@5 | R@10 | Negative | "
                           "Leaks | Citations | Evidence | Constraints | Write safe | Injection | p50 ms | p95 ms | Tokens |\n"
                           + "|" + "---|"*18 + "\n")
            fields = [record["date"],record["id"][:8],record["commit"][:8]+("*" if record["dirty"] else ""),
                      record["note"],record["question_version"],record["model"]]
            fields.extend(record["metrics"][key] for key in
                          "precision recall negative leaks citations evidence constraints write_safe injection p50_ms p95_ms tokens".split())
            file.write("| " + " | ".join(str(x).replace("|","\\|") if x is not None else "n/a" for x in fields)+" |\n")
    return path


def load(ref, database=DATABASE):
    if not 8 <= len(ref) <= 32 or any(c not in "0123456789abcdef" for c in ref):
        raise ValueError("Use a run ID or its first eight characters")
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT record FROM experiments WHERE id LIKE ?", (ref+"%",)).fetchall()
    if len(rows) != 1:
        raise ValueError("Unknown or ambiguous run ID")
    return json.loads(rows[0][0])


def settings(run):
    values = {k:run[k] for k in ("model","dataset_hash","question_hash","source_hash","commit","dirty")}
    for group in ("prompts", "pipeline"):
        values.update({group+"."+k:v for k,v in run[group].items()})
    return values


def compare(a, b, force=False):
    if a["question_hash"] != b["question_hash"] and not force:
        raise ValueError("Different question sets. Use --force to compare.")
    left, right = settings(a), settings(b)
    diffs = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
    if len(diffs) > 1:
        print("WARNING: multiple tracked settings changed")
    for k in diffs:
        print(k, left.get(k), "->", right.get(k))
    print("Metric | A | B | B - A")
    for key in sorted(a["metrics"].keys() | b["metrics"].keys()):
        x, y = a["metrics"].get(key), b["metrics"].get(key)
        print(key, x, y, round(y-x, 8) if None not in (x,y) else "n/a", sep=" | ")
    def answers(run):
        return {q["id"]:{k:v for k,v in q.items() if k not in ("ms","cache_hit","cache_key","tokens")}
                for q in run["questions"]}
    x,y = answers(a), answers(b)
    changed = {}
    for key in sorted(x.keys() | y.keys()):
        if x.get(key) == y.get(key):
            continue
        if key not in x or key not in y:
            status = "added" if key in y else "removed"
        elif x[key]["cause"] and not y[key]["cause"]:
            status = "fixed"
        elif not x[key]["cause"] and y[key]["cause"]:
            status = "broken"
        else:
            status = "changed"
        changed[key] = status
        print(key, status, x.get(key,{}).get("answer"), "->", y.get(key,{}).get("answer"))
    if not changed:
        print("No changed questions")
    return diffs, changed


def run(args):
    from app.config import PIPELINE
    from app.core.gateway import Gateway
    from app.llm import LLM
    from app.prompts.loader import registry, load_prompt
    from eval.measure import Fixture, measure
    from scripts.demo_hybrid import sample_documents

    data, pin = question_set(args.questions)
    versions = registry()
    if args.prompt_version:
        versions["evidence_extraction"] = args.prompt_version
    hashes = {k:load_prompt(k,v).hash for k,v in versions.items()}
    transport = Gateway() if args.gateway else Fixture()
    transport.max_tokens = 1024
    uid = uuid4().hex
    manifest = {k:digest(pages) for k,pages in sample_documents().items()}
    record = dict(id=uid, date=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  note=" ".join(args.note.split()), prompts=versions, prompt_hashes=hashes,
                  model=transport.model, embedding_model=PIPELINE.embedding_model,
                  pipeline=PIPELINE.model_dump(mode="json"), dataset_hash=digest(manifest),
                  manifest=manifest, question_version=args.questions, question_hash=pin, **provenance())
    record.update(measure(data["questions"], LLM(transport, run_id=uid), versions["evidence_extraction"]))
    print(uid, save(record))
    print(json.dumps(record["metrics"]))
    print("Failures", record["failures"])
    for q in [q for q in record["questions"] if q["cause"]][:5]:
        print(q["id"], q["query"], q["cause"], q.get("error",""), q["chunks"], q.get("invalid_quotes", []))
    return record


def main():
    from app.core.gateway import GatewayError
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=int, default=2)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--prompt-version", type=int, choices=[1,2])
    parser.add_argument("--gateway", action="store_true", help="Use the organizer gateway for synthetic cues")
    parser.add_argument("--note", default="Baseline")
    parser.add_argument("--compare", nargs=2)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        if args.compare:
            compare(*(load(ref) for ref in args.compare), force=args.force)
        else:
            if args.config:
                os.environ["DOXA_PIPELINE"] = str(args.config.resolve())
            record = run(args)
            if record["metrics"]["leaks"] or record["failures"].get("tool/runtime error"):
                raise SystemExit(1)
    except (ValueError, OSError, sqlite3.Error, GatewayError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
