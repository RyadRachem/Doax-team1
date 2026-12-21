"""Job-scoped passage retrieval with local E5, SQLite FTS5 and cited skill checks."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal

from app.extraction.profile import TOOL_PATTERNS
from app.schemas.candidate import SkillEvidence
from app.config import PIPELINE
from .criteria import Category, Requirement, SearchCriteria
from .vector_store import Entry, VectorStore


def skill_key(name: str) -> str:
    name = " ".join(name.split())
    for tool, pattern in TOOL_PATTERNS.items():
        if pattern.fullmatch(name):
            return tool.casefold()
    return name.casefold()


def tokens(text: str) -> list[str]:
    # Preserve technical names that the default SQLite tokenizer would split.
    text = re.sub(r"\bpower[\s·]*bi\b", "powerbi", text.casefold())
    text = re.sub(r"\bc\+\+(?![\w+])", "cplusplus", text)
    text = re.sub(r"\bc#(?![\w#])", "csharp", text)
    return re.findall(r"\w+", text)


@dataclass(frozen=True)
class Passage:
    document_id: str
    page: int
    line_start: int
    line_end: int
    excerpt: str = field(repr=False)


@dataclass(frozen=True)
class Check:
    skill: str
    status: Literal["met", "weak", "missing", "conflict", "review"]
    document_id: str | None = None
    evidence: SkillEvidence | None = field(default=None, repr=False)
    category: Category | None = None
    minimum_months: int | None = None


@dataclass(frozen=True)
class Match:
    application_id: str
    passage: Passage
    checks: tuple[Check, ...]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS passages (
    id TEXT UNIQUE, application TEXT, document TEXT, page INTEGER,
    first_line INTEGER, last_line INTEGER, excerpt TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(body, content='');
CREATE TABLE IF NOT EXISTS proofs (
    application TEXT, document TEXT, skill TEXT, kind TEXT, evidence TEXT
);
CREATE INDEX IF NOT EXISTS proof_lookup ON proofs(application, skill);
CREATE TABLE IF NOT EXISTS ready (collection_id TEXT);
"""


def sync_linked(path: Path, entries: list[Entry], store: VectorStore, encoder, progress=None):
    """Offline full refresh. An interrupted sync must not leave hybrid search enabled."""
    if not store.linked or not entries or any(not e.application or not e.document for e in entries):
        raise ValueError("Hybrid indexing requires a complete linked snapshot")
    with closing(sqlite3.connect(path)) as db:
        db.executescript(_SCHEMA)
        with db:
            db.execute("DELETE FROM ready")
        report = store.sync(entries, encoder, progress)
        with db:
            db.execute("DELETE FROM passages")
            db.execute("INSERT INTO terms(terms) VALUES ('delete-all')")
            db.execute("DELETE FROM proofs")
            for entry in entries:
                c = entry.chunk
                row = db.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?)",
                                 (entry.key(), entry.application, entry.document,
                                  c.page, c.start, c.end, c.text))
                db.execute("INSERT INTO terms(rowid,body) VALUES (?,?)",
                           (row.lastrowid, " ".join(tokens(c.text))))
                db.executemany("INSERT INTO proofs VALUES (?,?,?,?,?)", (
                    (entry.application, entry.document, skill_key(item.skill),
                     item.evidence_type, item.model_dump_json()) for item in entry.evidence
                ))
            db.execute("INSERT INTO ready VALUES (?)", (str(store.collection.id),))
    return report


def _passages(db, scope, query, vector_ids, depth):
    # Only generated, quoted words enter MATCH. User syntax cannot change the query.
    words = dict.fromkeys(tokens(query))
    ranks = defaultdict(float)
    if words:
        expression = " OR ".join(f'"{word}"' for word in words)
        rows = db.execute("""
            SELECT p.id FROM terms JOIN passages p ON p.rowid = terms.rowid
            WHERE terms MATCH ? AND p.application IN (SELECT value FROM json_each(?))
            ORDER BY bm25(terms), p.id LIMIT ?
        """, (expression, scope, depth))
        for rank, (key,) in enumerate(rows, 1):
            ranks[key] += PIPELINE.hybrid_weights[0] / (PIPELINE.rrf_k + rank)
    for rank, key in enumerate(vector_ids, 1):
        ranks[key] += PIPELINE.hybrid_weights[1] / (PIPELINE.rrf_k + rank)

    # Reciprocal rank fusion. Retain only the best passage per application so
    # a long CV cannot accumulate extra points simply by having more chunks.
    best = {}
    rows = db.execute("""
        SELECT id, application, document, page, first_line, last_line, excerpt
        FROM passages WHERE id IN (SELECT value FROM json_each(?))
          AND application IN (SELECT value FROM json_each(?)) ORDER BY id
    """, (json.dumps(list(ranks)), scope))
    for key, application, *source in rows:
        if application not in best or ranks[key] > best[application][0]:
            best[application] = (ranks[key], Passage(*source))
    return best


def _evaluate(rule: Requirement, doc=None, evidence=None) -> Check:
    status = "missing"
    if evidence:
        professional = evidence.evidence_type == "professional_project"
        if rule.category == "excluded":
            status = "conflict" if professional else "review"
        else:
            enough = not rule.minimum_months or (evidence.duration_months or 0) >= rule.minimum_months
            status = "met" if professional and enough else "weak"
    return Check(rule.name, status, doc, evidence, rule.category, rule.minimum_months)


def _checks(db, applications, skills):
    # Look across all permitted documents of each retrieved application, even
    # when the best evidence is on a different page from the retrieved excerpt.
    found = defaultdict(dict)
    if skills and applications:
        rows = db.execute("""
            SELECT application, skill, document, evidence FROM (
                SELECT *, row_number() OVER (
                    PARTITION BY application, skill ORDER BY
                    CASE kind WHEN 'professional_project' THEN 0
                              WHEN 'academic_project' THEN 1
                              WHEN 'training_only' THEN 2 ELSE 3 END,
                    json_extract(evidence, '$.duration_months') DESC, document, rowid
                ) AS position FROM proofs
                WHERE application IN (SELECT value FROM json_each(?))
                  AND skill IN (SELECT value FROM json_each(?))
            ) WHERE position = 1
        """, (json.dumps(list(applications)), json.dumps(list(skills))))
        for app, key, doc, payload in rows:
            evidence = SkillEvidence.model_validate_json(payload)
            found[app][key] = _evaluate(skills[key], doc, evidence)
    return {app: tuple(found[app].get(k) or _evaluate(rule) for k, rule in skills.items())
            for app in applications}


def search_cvs(query: str, *, authorized_ids: set[str], store: VectorStore, encoder,
               path: Path, skills: tuple[str, ...] | list[str] = (), limit: int = PIPELINE.top_k) -> list[Match]:
    """Internal tool. Only trusted backend code may supply the current job's scope.

    Explicit skills check for professional usage. Partial evidence remains visible
    for review. The top passages cannot establish an exhaustive match count.
    """
    if (not isinstance(skills, (tuple, list)) or len(skills) > 12 or
            any(not isinstance(s, str) or not s.strip() or len(s) > 60 for s in skills)):
        raise ValueError("Provide up to 12 skill names")
    criteria = SearchCriteria(query, tuple(Requirement(s.strip()) for s in skills))
    return search_by_criteria(criteria, authorized_ids=authorized_ids, store=store, encoder=encoder,
                              path=path, limit=limit)


def search_by_criteria(criteria: SearchCriteria, *, authorized_ids: set[str], store: VectorStore,
                       encoder, path: Path, limit: int = PIPELINE.top_k) -> list[Match]:
    """Apply skill priorities inside the retrieved pool, before limiting the results."""
    if not store.linked:
        raise PermissionError("Unlinked CVs cannot be searched")
    if not isinstance(authorized_ids, (set, frozenset)) or not authorized_ids:
        return []
    scope = frozenset(authorized_ids)
    if any(not isinstance(key, str) or not key.strip() for key in scope):
        raise ValueError("Invalid application scope")
    query = criteria.query
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        raise ValueError("Provide a question of 1 to 500 characters")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Limit must be 1 through 20")
    requested = {skill_key(rule.name): rule for rule in criteria.skills}
    depth = min(50, max(20, limit * 4))
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM ready WHERE collection_id=?", (str(store.collection.id),)).fetchone():
            raise RuntimeError("Complete the linked index refresh before searching")
        vectors = store.search(query, encoder, authorized_ids=scope, limit=depth)
        text = " ".join([query, *(k for k, rule in requested.items() if rule.category != "excluded")])
        best = _passages(db, json.dumps(sorted(scope)), text, [hit["id"] for hit in vectors], depth)
        checks = _checks(db, best.keys(), requested)

    def order(app):
        def coverage(category):
            items = [item for item in checks[app] if item.category == category]
            return -sum(item.status == "met" for item in items), sum(item.status == "missing" for item in items)
        return coverage("must_have"), coverage(None), coverage("nice_to_have"), -best[app][0], app

    eligible = (app for app in best if not any(c.status == "conflict" for c in checks[app]))
    return [Match(app, best[app][1], checks[app]) for app in sorted(eligible, key=order)[:limit]]
