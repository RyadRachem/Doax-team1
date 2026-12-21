"""Saved conversations: a manager can close the app, come back and continue where they stopped."""

import uuid
from datetime import UTC, datetime

from app.core.exceptions import NotFoundError
from app.database.connection import connect
from app.schemas.conversation import ConversationState, ConversationSummary, Message

KIND_REQUEST_ASSISTANT = "request_assistant"
KIND_ASSISTANT = "assistant"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ConversationStore:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def create(self, owner_id: str, language: str, kind: str = KIND_REQUEST_ASSISTANT) -> ConversationState:
        timestamp = now()
        state = ConversationState(id=f"conv_{uuid.uuid4().hex[:12]}", owner_id=owner_id, language=language,
                                  created_at=timestamp, updated_at=timestamp)
        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO conversations (id, owner_id, kind, state, updated_at) VALUES (?, ?, ?, ?, ?)",
                (state.id, owner_id, kind, state.model_dump_json(), timestamp),
            )
        return state

    def get(self, conversation_id: str, owner_id: str, kind: str = KIND_REQUEST_ASSISTANT) -> ConversationState:
        """Ownership is checked here, so no caller can forget it."""
        with connect(self.db_path) as db:
            row = db.execute("SELECT owner_id, kind, state FROM conversations WHERE id = ?",
                             (conversation_id,)).fetchone()
        if row is None or row["owner_id"] != owner_id or row["kind"] != kind:
            raise NotFoundError("Conversation introuvable.")  # same message: never reveal it exists
        return ConversationState.model_validate_json(row["state"])

    def save(self, state: ConversationState) -> ConversationState:
        state.updated_at = now()
        with connect(self.db_path) as db:
            db.execute("UPDATE conversations SET state = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                       (state.model_dump_json(), state.updated_at, state.id, state.owner_id))
        return state

    def exists(self, conversation_id: str) -> bool:
        with connect(self.db_path) as db:
            return db.execute("SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)).fetchone() is not None

    def add_message(self, conversation_id: str, role: str, content: str) -> Message:
        message = Message(role=role, content=content, created_at=now())
        with connect(self.db_path) as db:
            db.execute("INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                       (conversation_id, role, content, message.created_at))
        return message

    def messages(self, conversation_id: str, limit: int | None = None) -> list[Message]:
        """All messages in order, or only the last `limit` ones."""
        with connect(self.db_path) as db:
            if limit:
                rows = db.execute(
                    "SELECT * FROM (SELECT role, content, created_at, id FROM messages WHERE conversation_id = ? "
                    "ORDER BY id DESC LIMIT ?) ORDER BY id", (conversation_id, limit)).fetchall()
            else:
                rows = db.execute("SELECT role, content, created_at FROM messages WHERE conversation_id = ? "
                                  "ORDER BY id", (conversation_id,)).fetchall()
        return [Message(role=r["role"], content=r["content"], created_at=r["created_at"]) for r in rows]

    def list_for_owner(self, owner_id: str, include_archived: bool = False,
                       kind: str = KIND_REQUEST_ASSISTANT) -> list[ConversationSummary]:
        with connect(self.db_path) as db:
            rows = db.execute("SELECT state FROM conversations WHERE owner_id = ? AND kind = ? "
                              "ORDER BY updated_at DESC", (owner_id, kind)).fetchall()
        states = [ConversationState.model_validate_json(r["state"]) for r in rows]
        return [
            ConversationSummary(id=s.id, title=s.title, status=s.status, archived=s.archived, updated_at=s.updated_at)
            for s in states if include_archived or not s.archived
        ]
