"""Append-only recruitment snapshots. Only trusted mock handlers call the write methods."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
from app.audit import CURRENT

SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions(
 entity TEXT, id TEXT, version INTEGER, recruitment TEXT NOT NULL,
 body TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(entity,id,version));
CREATE INDEX IF NOT EXISTS recruitment_history ON revisions(recruitment,entity);
CREATE TABLE IF NOT EXISTS annotations(
 entity TEXT, id TEXT, version INTEGER, kind TEXT, actor TEXT, note TEXT,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(entity,id,version) REFERENCES revisions(entity,id,version));
CREATE TABLE IF NOT EXISTS documents(
 id TEXT, version INTEGER, pdf BLOB NOT NULL, PRIMARY KEY(id,version));
"""


def required(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Nonblank text required")
    return text.strip()


def latest(db, entity, key):
    return db.execute("SELECT * FROM revisions WHERE entity=? AND id=? ORDER BY version DESC LIMIT 1",
                      (entity, key)).fetchone()


def body(row):
    if row is None:
        raise LookupError("Missing revision")
    return json.loads(row["body"])


def append(db, entity, key, recruitment, data, actor, expected):
    if key != required(key) or recruitment != required(recruitment):
        raise ValueError("Identifiers must not contain surrounding whitespace")
    if type(expected) is not int or expected < 0:
        raise ValueError("Invalid expected version")
    current = latest(db, entity, key)
    if current and current["recruitment"] != recruitment:
        raise ValueError("Entity belongs to another recruitment")
    if expected != (current["version"] if current else 0):
        raise ValueError("Stale or locked revision")
    db.execute("INSERT INTO revisions(entity,id,version,recruitment,body,actor) VALUES(?,?,?,?,?,?)",
               (entity, required(key), expected+1, required(recruitment),
                json.dumps(data, allow_nan=False), required(actor)))
    trace = CURRENT.get()
    if trace:
        trace.changed(db, entity, key, expected, expected+1)
    return expected+1


class Backend:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "history.sqlite3"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def publish(self, entity, recruitment, content, actor, expected=0):
        # These four entities use recruitment ID as their stable mock identifier.
        if entity == "rubric":
            if not isinstance(content, dict) or not content:
                raise ValueError("Missing criteria")
            for name, rule in content.items():
                required(name)
                if (not isinstance(rule, dict) or set(rule) != {"weight", "scale_max"}
                        or any(type(value) is not int for value in rule.values())
                        or not 1 <= rule["weight"] <= 100 or not 2 <= rule["scale_max"] <= 20):
                    raise ValueError("Invalid criterion")
        elif entity in ("hiring_request", "posting", "search_strategy"):
            content = required(content)
        else:
            raise ValueError("Unsupported publication")
        with self.transaction() as db:
            return append(db, entity, recruitment, recruitment, {"content":content}, actor, expected)

    def review(self, entity, recruitment, version, hr_user, comment=""):
        if entity not in ("hiring_request", "posting", "search_strategy"):
            raise ValueError("Invalid review target")
        kind = "comment" if entity == "hiring_request" else "approved"
        if kind == "comment":
            required(comment)
        with self.transaction() as db:
            current = latest(db, entity, recruitment)
            if not current or type(version) is not int or not 1 <= version <= current["version"]:
                raise LookupError("Unknown revision")
            if kind == "approved" and version != current["version"]:
                raise ValueError("Approval targets a superseded revision")
            db.execute("INSERT INTO annotations(entity,id,version,kind,actor,note) VALUES(?,?,?,?,?,?)",
                       (entity, recruitment, version, kind, required(hr_user), comment))
            if trace := CURRENT.get():
                trace.changed(db, entity, recruitment, version, version)

    def interview(self, recruitment, interview_id, candidate, actor):
        with self.transaction() as db:
            rubric = latest(db, "rubric", recruitment)
            posting = latest(db, "posting", recruitment)
            criteria = body(rubric)["content"]
            if not posting or not db.execute("""SELECT 1 FROM annotations WHERE entity='posting'
                AND id=? AND version=? AND kind='approved'""", (recruitment, posting["version"])).fetchone():
                raise ValueError("Current posting needs HR approval")
            lock = db.execute("""INSERT INTO annotations(entity,id,version,kind,actor,note)
                SELECT 'rubric',?,?,'locked',?,? WHERE NOT EXISTS
                (SELECT 1 FROM annotations WHERE entity='rubric' AND id=? AND version=? AND kind='locked')""",
                (recruitment, rubric["version"], required(actor), interview_id, recruitment, rubric["version"]))
            if lock.rowcount and (trace := CURRENT.get()):
                trace.changed(db, "rubric", recruitment, rubric["version"], rubric["version"])
            data = dict(candidate=required(candidate), criteria=criteria, rubric_version=rubric["version"],
                        posting_version=posting["version"])
            return append(db, "interview", interview_id, recruitment, data, actor, 0)

    def submit(self, interview_id, scores, actor):
        with self.transaction() as db:
            interview = latest(db, "interview", interview_id)
            data = body(interview)
            self._scores(data, scores)
            return append(db, "evaluation", interview_id, interview["recruitment"], data, actor, 0)

    @staticmethod
    def _scores(data, scores):
        criteria = data["criteria"]
        if not isinstance(scores, dict) or scores.keys() != criteria.keys() or any(
                type(v) is not int or not 0 <= v <= criteria[k]["scale_max"] for k,v in scores.items()):
            raise ValueError("Scores must match the frozen criteria and scales")
        data.update(scores=scores, locked=True)

    def amend(self, interview_id, scores, actor, reason, expected):
        with self.transaction() as db:
            prior = latest(db, "evaluation", interview_id)
            data = body(prior)
            self._scores(data, scores)
            data.update(amends=expected, reason=required(reason))
            return append(db, "evaluation", interview_id, prior["recruitment"], data, actor, expected)

    def decide(self, recruitment, application, outcome, actor, expected=0, reason=""):
        data = dict(outcome=required(outcome), reason=required(reason) if expected else reason)
        with self.transaction() as db:
            return append(db, "decision", application, recruitment, data, actor, expected)
