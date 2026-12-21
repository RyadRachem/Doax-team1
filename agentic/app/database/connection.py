"""Local SQLite file for agent state. One connection per operation keeps it safe across threads."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    owner_id    TEXT NOT NULL,
    kind        TEXT NOT NULL,
    state       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conversations_owner ON conversations (owner_id, updated_at);

CREATE TABLE IF NOT EXISTS messages (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id  TEXT NOT NULL REFERENCES conversations (id),
    role             TEXT NOT NULL,
    content          TEXT NOT NULL,
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages (conversation_id, id);

-- Actions the assistant prepared and that wait for the user's click (or were confirmed, cancelled...).
CREATE TABLE IF NOT EXISTS pending_actions (
    id               TEXT PRIMARY KEY,
    conversation_id  TEXT NOT NULL,
    owner_id         TEXT NOT NULL,
    action_type      TEXT NOT NULL,
    status           TEXT NOT NULL,
    payload          TEXT NOT NULL,
    expires_at       TEXT,
    updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pending_conversation ON pending_actions (conversation_id, action_type, status);

-- Orchestration runs (planner / executor / replanner), paused while waiting for approval.
CREATE TABLE IF NOT EXISTS plan_runs (
    id          TEXT PRIMARY KEY,
    owner_id    TEXT NOT NULL,
    workflow    TEXT NOT NULL,
    status      TEXT NOT NULL,
    payload     TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

-- Interview kits per interview, delivered to the assessors who sit in it.
CREATE TABLE IF NOT EXISTS interview_kits (
    interview_id    TEXT PRIMARY KEY,
    recruitment_id  TEXT NOT NULL,
    application_id  TEXT NOT NULL,
    payload         TEXT NOT NULL
);

-- Stand-ins for the backend until its scheduling and notification APIs exist.
CREATE TABLE IF NOT EXISTS mock_interviews (
    interview_id  TEXT PRIMARY KEY,
    payload       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mock_notifications (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key  TEXT NOT NULL,
    recipient        TEXT NOT NULL,
    kind             TEXT NOT NULL,
    payload          TEXT NOT NULL,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS mock_idempotency (
    key     TEXT PRIMARY KEY,
    result  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mock_unavailability (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    assessor_id  TEXT NOT NULL,
    payload      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mock_applications (
    application_id  TEXT PRIMARY KEY,
    payload         TEXT NOT NULL
);

-- Stand-in for the backend until its hiring-request API exists.
CREATE TABLE IF NOT EXISTS mock_hiring_requests (
    request_id  TEXT PRIMARY KEY,
    manager_id  TEXT NOT NULL,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


@contextmanager
def connect(path: str) -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db(path: str) -> None:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.executescript(SCHEMA)
