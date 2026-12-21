"""Approved candidate e-mails: approval verification, content hashing, placeholder substitution,
persistence, after-commit delivery, and independent retry.

The internal evaluator approves the exact subject and body inside the AI assistant's PENDING
ACTION card. The backend never stores drafts separately; instead it:
  1. Verifies the authenticated user matches `approved_by` and holds the required permission.
  2. Recomputes the canonical SHA-256 over the exact approved subject and body for each recipient.
  3. Validates link placeholders against each candidate's interview list (no foreign links).
  4. Persists one `candidate_messages` row per (operation_key, candidate_id) with placeholders
     intact (signed URLs are never persisted or logged in the audit trail).
  5. Substitutes fresh HMAC-signed links and sends via SMTP after the DB transaction commits.
  6. Allows retrying `failed` messages independently (and `unknown` only with explicit human
     confirmation) without repeating the scheduling operation.
"""

import hashlib
import hmac
import json
import re
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import ai_assisted_var, operation_key_var
from app.core.database import independent_session
from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.security import utcnow
from app.dependencies.scope import Scope
from app.models import Application, Candidate, CandidateMessage, Interview, User
from app.modules.gestion_evaluateur_interne import repository as repo
from app.services import audit, language, links
from app.services.email import deliver
from app.services.hooks import after_commit
from app.services.workflow.engine import mark_message

# Agreed canonical placeholders inside approved e-mail bodies:
#   {{confirm_url:<interview_public_id>}}
#   {{reschedule_url:<interview_public_id>}}
#   {{confirm_url}} / {{reschedule_url}} (allowed only when the message targets 1 interview)
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)(?::([A-Za-z0-9_-]+))?\s*\}\}")
_ALLOWED_PLACEHOLDERS = {"confirm_url", "reschedule_url"}
_MAX_APPROVAL_SKEW = timedelta(minutes=5)


def compute_content_sha256(messages: Iterable[object]) -> str:
    """Canonical SHA-256 over the exact approved subject and body per recipient.

    Format agreed with the Agentic AI team:
        json.dumps(
            [{"body": ..., "candidate_id": ..., "subject": ...}, ...]  # sorted by candidate_id
            ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
    """
    payload = [
        {
            "candidate_id": m.candidate_id,
            "subject": m.subject,
            "body": m.body,
        }
        for m in sorted(messages, key=lambda item: item.candidate_id)
    ]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _validation_error(path: str, code: str, message: str = "Invalid request") -> AppError:
    return AppError(422, "validation_error", message, [{"path": path, "code": code}])


def verify_approval(
    actor: User,
    approval,
    messages: list,
    *,
    header_key: str | None = None,
    now: datetime | None = None,
) -> str:
    """Verifies approver identity, timestamp, operation key consistency, recipient uniqueness,
    and canonical content hash. Returns the canonical content SHA-256."""
    if not messages:
        raise _validation_error("body.messages", "messages_required")
    seen_candidates: set[str] = set()
    for idx, msg in enumerate(messages):
        if msg.candidate_id in seen_candidates:
            raise _validation_error(
                f"body.messages.{idx}.candidate_id",
                "duplicate_candidate_message",
                "Only one email per affected candidate is allowed",
            )
        seen_candidates.add(msg.candidate_id)

    if approval.approved_by != actor.public_id:
        raise forbidden(
            "approver_mismatch",
            "The approved_by user must match the authenticated user confirming the operation",
        )

    now = now or utcnow()
    if approval.approved_at > now + _MAX_APPROVAL_SKEW:
        raise _validation_error(
            "body.approval.approved_at",
            "approval_in_future",
            "Approval timestamp cannot be in the future",
        )

    op_key = header_key or operation_key_var.get()
    if op_key and op_key != approval.pending_action_id:
        raise AppError(
            422,
            "operation_key_mismatch",
            "Idempotency-Key header must match approval.pending_action_id",
        )

    digest = compute_content_sha256(messages)
    if not hmac.compare_digest(digest, approval.content_sha256.lower()):
        raise AppError(
            422,
            "content_hash_mismatch",
            "The message content does not match the approved content_sha256",
        )
    return digest


def check_placeholders(body: str, interview_ids: list[str], path: str) -> None:
    """Ensures every {{...}} token is a valid link placeholder targeting one of `interview_ids`."""
    allowed = set(interview_ids)
    for match in _PLACEHOLDER_RE.finditer(body):
        kind, ref = match.group(1), match.group(2)
        if kind not in _ALLOWED_PLACEHOLDERS:
            raise _validation_error(
                path, "unknown_placeholder", f"Unknown placeholder {{{{{kind}}}}}"
            )
        if ref is None:
            if len(interview_ids) != 1:
                raise _validation_error(
                    path,
                    "ambiguous_placeholder",
                    f"Use {{{{{kind}:<interview_id>}}}} when targeting multiple interviews",
                )
        elif ref not in allowed:
            raise _validation_error(
                path,
                "foreign_interview_placeholder",
                f"Placeholder references interview {ref} which is not in this message",
            )


def render_body(db: Session, body: str, interview_ids: list[str]) -> str:
    """Substitutes link placeholders with freshly signed HMAC URLs (called at send time only)."""
    if not _PLACEHOLDER_RE.search(body):
        return body
    rows = db.execute(
        select(Interview, Application.public_id)
        .join(Application, Application.id == Interview.application_id)
        .where(Interview.public_id.in_(interview_ids))
    ).all()
    url_cache = {iv.public_id: links.urls(iv, app_pid) for iv, app_pid in rows}

    def _replace(match: re.Match[str]) -> str:
        kind, ref = match.group(1), match.group(2)
        target_id = ref if ref is not None else interview_ids[0]
        return url_cache[target_id][kind]

    return _PLACEHOLDER_RE.sub(_replace, body)


def _deliver_message_now(message_id: int) -> None:
    """Sends one persisted CandidateMessage in its own transaction after commit."""
    with independent_session() as db:
        msg = db.get(CandidateMessage, message_id, with_for_update=True)
        if msg is None or msg.status != "queued":
            return
        cand = db.get(Candidate, msg.candidate_id)
        now = utcnow()
        msg.attempts += 1
        if not cand or not cand.email:
            mark_message(msg, "failed", now, "candidate_email_missing")
            return
        rendered = render_body(db, msg.body, msg.interview_ids)
        purpose = f"candidate_{msg.kind}"
        log = deliver(
            db,
            purpose=purpose,
            to=cand.email,
            subject=msg.subject,
            body=rendered,
            object_ref=msg.public_id,
            attempt=msg.attempts,
        )
        mark_message(msg, log.status, now, log.error)


def _schedule_delivery(db: Session, message_id: int) -> None:
    after_commit(db, lambda mid=message_id: _deliver_message_now(mid))


def _resolve_and_check_targets(
    db: Session,
    scope: Scope,
    messages: list,
    *,
    allowed_interviews: dict[str, tuple[Interview, Candidate]] | None = None,
) -> list[tuple[object, Candidate, list[Interview]]]:
    """Resolves every recipient and interview, enforcing scope, candidate ownership, and
    placeholder validity. When `allowed_interviews` is provided (replanning), every referenced
    interview must belong to that affected set."""
    resolved = []
    for idx, m in enumerate(messages):
        check_placeholders(m.body, m.interview_ids, f"body.messages.{idx}.body")
        ivs: list[Interview] = []
        cands: dict[str, Candidate] = {}
        for iv_pid in m.interview_ids:
            if allowed_interviews is not None:
                entry = allowed_interviews.get(iv_pid)
                if entry is None:
                    raise _validation_error(
                        f"body.messages.{idx}.interview_ids",
                        "interview_not_in_changes",
                        f"Interview {iv_pid} is not part of the applied changes",
                    )
                iv, cand = entry
            else:
                iv = repo.get_interview(db, scope, iv_pid)
                if iv is None:
                    raise not_found(f"Interview {iv_pid} not found")
                cand = db.scalar(
                    select(Candidate)
                    .join(Application, Application.candidate_id == Candidate.id)
                    .where(Application.id == iv.application_id)
                )
            if cand.public_id != m.candidate_id:
                raise _validation_error(
                    f"body.messages.{idx}.candidate_id",
                    "candidate_interview_mismatch",
                    f"Interview {iv_pid} does not belong to candidate {m.candidate_id}",
                )
            ivs.append(iv)
            cands[cand.public_id] = cand
        resolved.append((m, cands[m.candidate_id], ivs))
    return resolved


def queue_approved_messages(
    db: Session,
    scope: Scope,
    actor: User,
    approval,
    messages: list,
    *,
    content_sha256: str,
    allowed_interviews: dict[str, tuple[Interview, Candidate]] | None = None,
    schedule_send: bool = True,
) -> list[CandidateMessage]:
    """Persists approved CandidateMessage rows (one per candidate), records audit entries with
    approval metadata, and queues SMTP delivery after commit."""
    resolved = _resolve_and_check_targets(
        db, scope, messages, allowed_interviews=allowed_interviews
    )
    existing_rows: list[CandidateMessage] = []
    ai_flag = ai_assisted_var.get()

    for m, cand, ivs in resolved:
        lang = m.language
        if lang is None:
            cv_lang = language.cv_languages(db, [ivs[0].application_id])[ivs[0].application_id]
            lang = language.email_language(cv_lang)
        row = CandidateMessage(
            operation_key=approval.pending_action_id,
            kind=m.kind,
            candidate_id=cand.id,
            primary_interview_id=ivs[0].id,
            interview_ids=[iv.public_id for iv in ivs],
            language=lang,
            subject=m.subject,
            body=m.body,
            content_sha256=content_sha256,
            approved_by=actor.id,
            approved_at=approval.approved_at,
            ai_assisted=ai_flag,
            status="queued",
            attempts=0,
        )
        db.add(row)
        db.flush()
        audit.record(
            db,
            actor_id=actor.id,
            action="candidate_message_approved",
            entity_type="candidate_message",
            entity_id=row.public_id,
            after={
                "kind": row.kind,
                "language": row.language,
                "interview_ids": row.interview_ids,
                "pending_action_id": approval.pending_action_id,
                "approved_by": approval.approved_by,
                "approved_at": approval.approved_at.isoformat(),
                "content_sha256": content_sha256,
                "status": row.status,
            },
        )
        existing_rows.append(row)
        if schedule_send:
            _schedule_delivery(db, row.id)

    return existing_rows


def _describe_rows(db: Session, rows: list[CandidateMessage]) -> list[dict]:
    if not rows:
        return []
    cand_ids = {r.candidate_id for r in rows}
    user_ids = {r.approved_by for r in rows}
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_(cand_ids)))}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids)))}
    return [
        {
            "id": r.public_id,
            "operation_key": r.operation_key,
            "kind": r.kind,
            "candidate_id": cands[r.candidate_id].public_id,
            "interview_ids": r.interview_ids,
            "language": r.language,
            "subject": r.subject,
            "content_sha256": r.content_sha256,
            "approved_by": users[r.approved_by].public_id,
            "approved_at": r.approved_at,
            "ai_assisted": r.ai_assisted,
            "status": r.status,
            "attempts": r.attempts,
            "last_error": r.last_error,
            "sent_at": r.sent_at,
            "created_at": r.created_at,
        }
        for r in rows
    ]


def describe_messages(db: Session, rows: list[CandidateMessage]) -> list[dict]:
    return _describe_rows(db, rows)


def _visible_message_stmt(scope: Scope):
    visible_iv_ids = repo.visible_interviews(scope).with_only_columns(Interview.id).subquery()
    return select(CandidateMessage).where(
        CandidateMessage.primary_interview_id.in_(select(visible_iv_ids.c.id))
    )


def list_messages(
    db: Session,
    scope: Scope,
    *,
    status: str | None = None,
    operation_key: str | None = None,
    interview_id: str | None = None,
) -> list[dict]:
    stmt = _visible_message_stmt(scope)
    if status:
        stmt = stmt.where(CandidateMessage.status == status)
    if operation_key:
        stmt = stmt.where(CandidateMessage.operation_key == operation_key)
    if interview_id:
        iv = repo.get_interview(db, scope, interview_id)
        if iv is None:
            return []
        stmt = stmt.where(CandidateMessage.primary_interview_id == iv.id)
    rows = list(db.scalars(stmt.order_by(CandidateMessage.id.desc()).limit(200)))
    return _describe_rows(db, rows)


def get_message(db: Session, scope: Scope, message_id: str) -> dict:
    row = db.scalar(_visible_message_stmt(scope).where(CandidateMessage.public_id == message_id))
    if row is None:
        raise not_found("Message not found")
    return _describe_rows(db, [row])[0]


def retry_message(
    db: Session,
    scope: Scope,
    actor: User,
    message_id: str,
    *,
    confirm_unknown_resend: bool = False,
) -> dict:
    """Queues an independent resend of a failed message (or an unknown one ONLY when the human
    explicitly confirms it did not arrive). Does not repeat any scheduling change."""
    row = db.scalar(
        _visible_message_stmt(scope)
        .where(CandidateMessage.public_id == message_id)
        .with_for_update(of=CandidateMessage)
    )
    if row is None:
        raise not_found("Message not found")
    if row.status == "unknown" and not confirm_unknown_resend:
        raise conflict(
            "unknown_outcome_requires_confirmation",
            "The previous SMTP outcome is unknown; confirm it did not arrive before resending",
        )
    before_status = row.status
    mark_message(row, "queued", utcnow())
    db.flush()
    audit.record(
        db,
        actor_id=actor.id,
        action="candidate_message_retry_queued",
        entity_type="candidate_message",
        entity_id=row.public_id,
        before={"status": before_status, "attempts": row.attempts},
        after={
            "status": row.status,
            "confirm_unknown_resend": confirm_unknown_resend,
        },
    )
    _schedule_delivery(db, row.id)
    return _describe_rows(db, [row])[0]
