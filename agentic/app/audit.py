"""Private run history. Store summaries and selected parameters, never model or HTTP bodies."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
from pathlib import Path
import re
import sqlite3
from time import time
from uuid import uuid4

from fastapi import Depends, HTTPException, Response

CURRENT = ContextVar("current_agent_run", default=None)
SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs(
 run_id TEXT PRIMARY KEY,user_id TEXT NOT NULL,role TEXT NOT NULL,request TEXT NOT NULL,
 status TEXT NOT NULL,results_summary TEXT NOT NULL DEFAULT '',pending_action_id TEXT UNIQUE,
 confirmation_status TEXT DEFAULT 'not_required',confirmed_by TEXT,confirmed_at REAL,expires_at REAL,
 model TEXT,tokens INTEGER DEFAULT 0,started_at REAL NOT NULL,finished_at REAL);
CREATE TABLE IF NOT EXISTS ai_action_log(
 id INTEGER PRIMARY KEY,run_id TEXT REFERENCES agent_runs(run_id),tool TEXT,params TEXT,
 results_summary TEXT,prompt_name TEXT,prompt_version INTEGER,model TEXT,
 input_tokens INTEGER,output_tokens INTEGER,cache_hit INTEGER,started_at REAL,finished_at REAL);
CREATE INDEX IF NOT EXISTS trace_actions ON ai_action_log(run_id);
CREATE TABLE IF NOT EXISTS action_payloads(
 pending_action_id TEXT PRIMARY KEY,tool TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS backend_audit_log(
 id INTEGER PRIMARY KEY,run_id TEXT NOT NULL,pending_action_id TEXT NOT NULL,
 source TEXT NOT NULL,confirmed_by TEXT NOT NULL,entity TEXT NOT NULL,entity_id TEXT NOT NULL,
 previous_version INTEGER,version INTEGER NOT NULL,created_at REAL NOT NULL);
"""


def clean(value):
    value = re.sub(r"(?i)\bbearer\s+\S+", "[redacted]", str(value))
    value = re.sub(r"(?i)\b(?:sk-[a-z0-9_-]{12,}|eyJ[\w-]+\.[\w-]+\.[\w-]+|doxa_private_\w+)",
                   "[redacted]", value)
    value = re.sub(r"(?<!\w)\+?\d(?:[ .()-]*\d){8,}(?!\w)", "[phone]", value)
    value = re.sub(r"(?i)\b(?:[\w-]*(?:token|password|api[_-]?key|secret))\s*[:=]\s*\S+",
                   "[redacted]", value)
    return re.sub(r"[\w.+-]+@[\w.-]+", "[email]", value)


def safe_params(value):
    if isinstance(value, dict):
        return {k: "[redacted]" if re.search(r"(?i)password|secret|authorization|api[_-]?key|token|filename", k)
                else safe_params(v) for k,v in value.items()}
    if isinstance(value, (list,tuple)):
        return [safe_params(item) for item in value]
    return clean(value) if isinstance(value,str) else value


def identity(actor):
    uid = getattr(actor, "user_id", None) or getattr(actor, "id", None)
    role = getattr(actor.role, "value", actor.role)
    if not uid or not role:
        raise PermissionError()
    return str(uid), str(role)


class Audit:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def start(self, actor, request, *, pending=None):
        uid, role = identity(actor)
        key = uuid4().hex if pending else None
        run = Run(self, uuid4().hex, key)
        now = time()
        with self.connect() as db:
            db.execute("""INSERT INTO agent_runs(run_id,user_id,role,request,status,pending_action_id,
                confirmation_status,expires_at,started_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (run.id, uid, role, clean(request), "pending" if key else "running", key,
                 "pending" if key else "not_required", now+300 if key else None, now))
            if pending:
                tool, payload = pending
                db.execute("INSERT INTO action_payloads VALUES(?,?,?)", (key,tool,json.dumps(payload)))
        return run

    def claim(self, actor, key, tool):
        uid, role = identity(actor)
        with self.connect() as db:
            row = db.execute("""SELECT * FROM agent_runs WHERE pending_action_id=? AND user_id=?
                AND role=? AND confirmation_status='pending'""", (key,uid,role)).fetchone()
            if not row:
                raise PermissionError()
            data = db.execute("SELECT payload FROM action_payloads WHERE pending_action_id=? AND tool=?",
                              (key,tool)).fetchone()
            if not data:
                raise PermissionError()
            db.execute("DELETE FROM action_payloads WHERE pending_action_id=?", (key,))
            now = time()
            if now >= row["expires_at"]:
                db.execute("""UPDATE agent_runs SET status='expired',confirmation_status='expired',
                    finished_at=? WHERE run_id=?""", (now,row["run_id"]))
            else:
                db.execute("""UPDATE agent_runs SET status='running',confirmation_status='confirmed',
                    confirmed_by=?,confirmed_at=? WHERE run_id=?""", (uid,now,row["run_id"]))
                return Run(self, row["run_id"], key), json.loads(data[0])
        raise ValueError("Expired action")

    def trace(self, actor, run_id):
        uid, role = identity(actor)
        with closing(sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM agent_runs WHERE run_id=? AND user_id=? AND role=?",
                             (run_id,uid,role)).fetchone()
            if not row:
                raise LookupError()
            result = dict(row)
            if row["status"] == "pending" and time() >= row["expires_at"]:
                result.update(status="expired", confirmation_status="expired", finished_at=row["expires_at"])
            actions = [dict(a) for a in db.execute(
                "SELECT * FROM ai_action_log WHERE run_id=? ORDER BY started_at,id", (run_id,))]
            for action in actions:
                action["params"] = json.loads(action["params"])
            result["actions"] = actions
            result["changed_versions"] = [dict(a) for a in db.execute(
                "SELECT * FROM backend_audit_log WHERE run_id=? ORDER BY id", (run_id,))]
            return result


class Run:
    def __init__(self, audit, run_id, key):
        self.audit, self.id, self.key = audit, run_id, key

    def action(self, tool, params, summary, *, started=None, prompt=None, model=None,
               incoming=None, outgoing=None, hit=None):
        now = time()
        with self.audit.connect() as db:
            db.execute("""INSERT INTO ai_action_log(run_id,tool,params,results_summary,prompt_name,
                prompt_version,model,input_tokens,output_tokens,cache_hit,started_at,finished_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (self.id,tool,json.dumps(safe_params(params)),clean(summary),
                prompt.name if prompt else None,prompt.version if prompt else None,model,
                incoming,outgoing,hit,started or now,now))
            if prompt:
                db.execute("UPDATE agent_runs SET model=?,tokens=tokens+?+? WHERE run_id=?",
                           (model,incoming,outgoing,self.id))

    @contextmanager
    def execute(self, tool, params):
        started = time()
        token = CURRENT.set(self)
        result = {"summary":"completed", "status":"completed"}
        try:
            yield result
        except BaseException as error:
            result.update(status="failed", summary=type(error).__name__)
            raise
        finally:
            CURRENT.reset(token)
            self.action(tool, params, result["summary"], started=started)
            with self.audit.connect() as db:
                db.execute("UPDATE agent_runs SET status=?,results_summary=?,finished_at=? WHERE run_id=?",
                           (result["status"],clean(result["summary"]),time(),self.id))

    def changed(self, db, entity, key, old, new):
        # Same database transaction as the entity change.
        cursor = db.execute("""INSERT INTO backend_audit_log(run_id,pending_action_id,source,confirmed_by,
            entity,entity_id,previous_version,version,created_at)
            SELECT run_id,pending_action_id,'via ai',confirmed_by,?,?,?,?,? FROM agent_runs
            WHERE run_id=? AND pending_action_id=? AND confirmation_status='confirmed' AND status='running'""",
            (entity,key,old,new,time(),self.id,self.key))
        if cursor.rowcount != 1:
            raise PermissionError("Missing confirmed action")


def install_runs(app, audit, dependency):
    @app.get("/agent/usage")
    def get_usage(response: Response, actor=Depends(dependency)):
        response.headers["Cache-Control"] = "private, no-store"
        uid, role = identity(actor)
        with closing(sqlite3.connect(audit.path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""WITH items AS (
              SELECT role,tokens,status,(SELECT tool FROM ai_action_log a WHERE a.run_id=r.run_id
                AND tool!='llm' ORDER BY a.id DESC LIMIT 1) scenario
              FROM agent_runs r WHERE user_id=? AND role=? AND status IN ('completed','failed'))
              SELECT role,scenario,count(*) runs,count(*)-count(tokens) unknown,
                sum(tokens) total_tokens,avg(tokens) average_tokens,max(tokens) worst_tokens
              FROM items GROUP BY role,scenario""",(uid,role))
            return {"scenarios":[dict(r) for r in rows]}

    @app.get("/agent/runs/{id}")
    def get_run(id: str, response: Response, actor=Depends(dependency)):
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return audit.trace(actor, id)
        except (LookupError, PermissionError):
            raise HTTPException(404, "Run unavailable") from None
