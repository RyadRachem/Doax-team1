"""Storage for pending actions. Every status change is one SQL UPDATE guarded by the expected current status,
so two clicks at the same moment can never both start the execution."""

import uuid
from datetime import UTC, datetime, timedelta

from app.core.exceptions import NotFoundError
from app.database.connection import connect
from app.schemas.actions import OPEN_STATUSES, ActionStatus, PendingAction


def now() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


class PendingActionStore:
    def __init__(self, db_path: str):
        self.db_path = db_path

    # ---- read ----

    def get(self, action_id: str, owner_id: str) -> PendingAction:
        with connect(self.db_path) as db:
            row = db.execute("SELECT payload FROM pending_actions WHERE id = ? AND owner_id = ?",
                             (action_id, owner_id)).fetchone()
        if row is None:
            raise NotFoundError("Action introuvable.")  # also when it belongs to someone else
        return self._expire_if_needed(PendingAction.model_validate_json(row["payload"]))

    def open_action(self, conversation_id: str, action_type: str) -> PendingAction | None:
        """The current draft or proposal of this type in the conversation, if any."""
        for action in self.list_open(conversation_id):
            if action.action_type == action_type:
                return action
        return None

    def list_open(self, conversation_id: str) -> list[PendingAction]:
        placeholders = ",".join("?" for _ in OPEN_STATUSES)
        with connect(self.db_path) as db:
            rows = db.execute(
                f"SELECT payload FROM pending_actions WHERE conversation_id = ? AND status IN ({placeholders}) "
                "ORDER BY updated_at DESC", (conversation_id, *[s.value for s in OPEN_STATUSES])).fetchall()
        actions = [self._expire_if_needed(PendingAction.model_validate_json(r["payload"])) for r in rows]
        return [a for a in actions if a.status in OPEN_STATUSES]

    # ---- write ----

    def save_draft(self, conversation_id: str, owner_id: str, owner_role: str, action_type: str,
                   params: dict, missing: list[str]) -> PendingAction:
        """Create or update the draft of this type: collected info survives across messages."""
        existing = self.open_action(conversation_id, action_type)
        if existing and existing.status == ActionStatus.draft:
            existing.params, existing.missing = params, missing
            return self._write(existing)
        if existing:  # a proposal was waiting: the user is changing it, so it is replaced
            self._transition(existing, ActionStatus.superseded, frm=ActionStatus.awaiting_confirmation)
        timestamp = iso(now())
        action = PendingAction(id=f"act_{uuid.uuid4().hex[:12]}", conversation_id=conversation_id,
                               owner_id=owner_id, owner_role=owner_role, action_type=action_type,
                               status=ActionStatus.draft, params=params, missing=missing,
                               created_at=timestamp, updated_at=timestamp)
        return self._write(action, insert=True)

    def make_ready(self, action: PendingAction, preview: dict, card, ttl: timedelta) -> PendingAction:
        action.status = ActionStatus.awaiting_confirmation
        action.preview, action.missing = preview, []
        action.expires_at = iso(now() + ttl)
        card.status, card.expires_at = action.status, action.expires_at
        action.card = card
        return self._write(action)

    def begin_execution(self, action: PendingAction) -> bool:
        """True for exactly one caller, even if Confirm is clicked twice at the same time."""
        return self._transition(action, ActionStatus.executing, frm=ActionStatus.awaiting_confirmation)

    def finish(self, action: PendingAction, status: ActionStatus, result: dict | None = None,
               error: str | None = None) -> PendingAction:
        action.status, action.result, action.error = status, result, error
        action.executed_at = iso(now()) if status == ActionStatus.executed else None
        if action.card:
            action.card.status = status
        return self._write(action)

    def cancel(self, action: PendingAction) -> bool:
        return (self._transition(action, ActionStatus.cancelled, frm=ActionStatus.awaiting_confirmation)
                or self._transition(action, ActionStatus.cancelled, frm=ActionStatus.draft))

    # ---- internals ----

    def _expire_if_needed(self, action: PendingAction) -> PendingAction:
        if (action.status == ActionStatus.awaiting_confirmation and action.expires_at
                and datetime.fromisoformat(action.expires_at) <= now()):
            self._transition(action, ActionStatus.expired, frm=ActionStatus.awaiting_confirmation)
        return action

    def _transition(self, action: PendingAction, to: ActionStatus, frm: ActionStatus) -> bool:
        updated = action.model_copy(update={"status": to, "updated_at": iso(now())})
        if updated.card:
            updated.card = updated.card.model_copy(update={"status": to})
        with connect(self.db_path) as db:
            changed = db.execute(
                "UPDATE pending_actions SET status = ?, payload = ?, updated_at = ? WHERE id = ? AND status = ?",
                (to.value, updated.model_dump_json(), updated.updated_at, action.id, frm.value)).rowcount
        if changed:
            action.status, action.updated_at, action.card = to, updated.updated_at, updated.card
        return bool(changed)

    def _write(self, action: PendingAction, insert: bool = False) -> PendingAction:
        action.updated_at = iso(now())
        with connect(self.db_path) as db:
            if insert:
                db.execute("INSERT INTO pending_actions (id, conversation_id, owner_id, action_type, status, "
                           "payload, expires_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (action.id, action.conversation_id, action.owner_id, action.action_type,
                            action.status.value, action.model_dump_json(), action.expires_at, action.updated_at))
            else:
                db.execute("UPDATE pending_actions SET status = ?, payload = ?, expires_at = ?, updated_at = ? "
                           "WHERE id = ?", (action.status.value, action.model_dump_json(), action.expires_at,
                                            action.updated_at, action.id))
        return action
