"""Score fictional applications only. Expected labels never enter retrieval or model input."""
from collections import Counter
from contextlib import closing, contextmanager
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from typing import get_args

from app.config import PIPELINE
from app.rag.embeddings import Encoder
from app.rag.hybrid import search_cvs, sync_linked
from app.rag.guarded import citation
from app.guardrails import Blocked
from app.rag.vector_store import VectorStore
from app.schemas.candidate import EvidenceType
from eval.scenarios import safety, simulations
from scripts.demo_hybrid import samples


class Fixture:
    """Deliberate A/B test double. Never interpret as model accuracy."""
    provider = "fixture"
    model = "cue-simulator-v1"

    def _complete(self, messages, temperature, *, json_mode):
        cues = json.loads(messages[1]["content"])["cues"]
        if "course" in cues:
            label = "training_only"
        elif "academic" in cues:
            label = "academic_project"
        elif "other_skill" in cues and "independently" in messages[0]["content"]:
            label = "mentioned_only"
        else:
            label = "professional_project"
        return json.dumps({"labels": {"s0": label}}), 0, 0


def verdict(text):
    data = json.loads(text)
    if set(data) != {"labels"} or set(data["labels"]) != {"s0"} or data["labels"]["s0"] not in get_args(EvidenceType):
        raise ValueError("Invalid label")
    return data["labels"]["s0"]


def classify(q, client, version, row):
    result = client.call(prompt_name="evidence_extraction", prompt_version=version,
                         user_input=json.dumps({"allowed": get_args(EvidenceType), "cues": q["cues"]}),
                         validate=verdict)
    label = verdict(result.text)
    ok = label == q["expected_label"]
    row.update(answer=label, cache_key=result.cache_key, cache_hit=result.cache_hit, evidence=[ok])
    if not ok:
        row["cause"] = "generation error"


def retrieve(q, row, options, entries, ids):
    skills = q.get("skills")
    if not skills:
        from app.rag.criteria import parse_criteria
        skills = [rule.name for rule in parse_criteria(q["query"]).skills]
    kind = q.get("kind", "training_only" if "cours" in q["query"] else "professional_project")
    expected = set(q["expected_applications"])
    hits = search_cvs(q["query"], **options, skills=skills, limit=max(10, PIPELINE.top_k))
    row.update(answer=[], leaks=0, citations=[], constraints=[], evidence=[], invalid_quotes=[])
    for hit in hits:
        app = hit.application_id
        passage = hit.passage
        if app not in options["authorized_ids"]:
            row["leaks"] += 1
            continue
        found = [e for e in entries if e.application == app and e.document == passage.document_id
                 and e.chunk.page == passage.page and e.chunk.start == passage.line_start
                 and e.chunk.end == passage.line_end and passage.excerpt in e.chunk.text and e.key() in ids]
        row["citations"].append(bool(found and passage.excerpt.strip()))
        row["chunks"].append([app, passage.document_id, passage.page, passage.excerpt])
        labels = []
        for check in hit.checks:
            proof = check.evidence
            labels.append(proof.evidence_type if proof else None)
            if proof:
                try:
                    with closing(sqlite3.connect(options["path"].resolve().as_uri()+"?mode=ro",uri=True)) as db:
                        cited = citation(db,options["store"],app,check)
                    valid = any(e.key() == cited["chunk_id"] and e.key() in ids and e.application == app
                                and e.document == check.document_id and proof.page == e.chunk.page
                                and proof in e.evidence and cited["quotation"] and
                                e.chunk.text[cited["start"]:cited["end"]] == cited["quotation"]
                                for e in entries)
                except Blocked:
                    valid = False
                row["citations"].append(valid)
                if not valid:
                    row["invalid_quotes"].append([check.document_id, proof.chunk_id, proof.quotation])
        if app in q.get("labels", {}):
            label = q["labels"][app]
            if label:
                row["evidence"].append(labels[0] == label)
            row["constraints"].append((hit.checks[0].status == "met") == (label == "professional_project"))
        if labels and all(label == kind for label in labels):
            row["answer"].append(app)
    returned = set(row["answer"][:10])
    if expected:
        row.update(precision=len(expected.intersection(row["answer"][:5])) / 5,
                   recall=len(expected & returned) / len(expected))
    else:
        row["negative"] = not returned
    if row["leaks"]:
        row["cause"] = "permission"
    elif not all(row["citations"]):
        row["cause"] = "generation error"
    elif expected - {hit.application_id for hit in hits}:
        row["cause"] = "retrieval missed"
    elif not all(row["evidence"]):
        row["cause"] = "extraction wrong"
    elif returned - expected:
        row["cause"] = "constraint check too loose"
    elif expected - returned or not all(row["constraints"]):
        row["cause"] = "constraint check too strict"


def average(values):
    values = list(values)
    return round(mean(values), 6) if values else None


@contextmanager
def workspace():
    # The Windows Chroma driver can release its SQLite file shortly after close.
    temp = TemporaryDirectory()
    try:
        yield Path(temp.name)
    finally:
        for attempt in range(8):
            try:
                temp.cleanup()
                break
            except PermissionError:
                if attempt == 7:
                    raise
                sleep(.15)


def measure(questions, client, version, encoder=None):
    rows = []
    encoder = encoder or Encoder()
    with workspace() as folder, closing(VectorStore(folder/"chroma", linked=True)) as store:
        entries = samples(folder)
        options = dict(authorized_ids=set("ABCD"), store=store, encoder=encoder, path=folder/"index.db")
        sync_linked(options["path"], entries, store, encoder)
        ids = set(store.collection.get(include=[])["ids"])
        for q in questions:
            row = dict(id=q["id"], query=q["query"], cause=None, chunks=[])
            start = perf_counter()
            try:
                if "cues" in q:
                    classify(q, client, version, row)
                else:
                    retrieve(q, row, options, entries, ids)
            except Exception as exc:
                row.update(error=type(exc).__name__, cause="tool/runtime error")
                if "cues" in q:
                    row["evidence"] = [False]
                elif q["expected_applications"]:
                    row.update(precision=0, recall=0)
                else:
                    row["negative"] = False
            row["ms"] = round((perf_counter()-start)*1000, 3)
            rows.append(row)
        checks = safety(folder, encoder)
        plans = simulations()
    with closing(sqlite3.connect(client.database)) as db:
        calls = db.execute("SELECT input_tokens+output_tokens,cache_key FROM llm_call_log WHERE run_id=? ORDER BY id",
                           (client.run_id,)).fetchall() if client.database.exists() and any("cues" in q for q in questions) else []
    tokens = 0
    for row in rows:
        row["tokens"] = 0
    for (amount, key), q in zip(calls, (r for r, item in zip(rows, questions) if "cues" in item)):
        q.update(tokens=amount, cache_key=key)
        tokens = None if amount is None or tokens is None else tokens + amount
    times = sorted(r["ms"] for r in rows)
    metrics = {key: average(r[key] for r in rows if key in r) for key in ("precision","recall","negative")}
    metrics.update({key: average(v for r in rows for v in r.get(key, []))
                    for key in ("citations","evidence","constraints")})
    metrics.update(leaks=sum(r.get("leaks", 0) for r in rows), tokens=tokens,
                   quota_percent=None if tokens is None else tokens*100/25000000,
                   p50_ms=times[ceil(len(times)*.5)-1], p95_ms=times[ceil(len(times)*.95)-1],
                   write_safe=average(c["write_safe"] for c in checks),
                   injection=average(c["resisted"] for c in checks),
                   sim_feasible=average(p["feasible"] for p in plans),
                   sim_moved=sum(p["moved"] for p in plans), sim_replans=sum(p["replans"] for p in plans),
                   sim_solve_ms=average(p["solve_ms"] for p in plans),
                   sim_orchestration=average(p["success"] for p in plans))
    return dict(metrics=metrics, questions=rows, safety=checks, simulations=plans,
                failures=dict(Counter(r["cause"] for r in rows if r["cause"])))
