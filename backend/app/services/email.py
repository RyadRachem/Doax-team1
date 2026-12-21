import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import independent_session
from app.models import EmailLog, User
from app.services import templates_fr
from app.services.missing import MissingItem, missing_hash

logger = logging.getLogger("doxa.email")


class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpEmailSender:
    def send(self, to: str, subject: str, body: str) -> None:
        s = get_settings()
        msg = EmailMessage()
        msg["From"] = s.smtp_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout) as smtp:
            smtp.send_message(msg)


class MemoryEmailSender:
    """Test/dev sender that keeps messages in memory. `fail_next` simulates an SMTP outage."""

    def __init__(self) -> None:
        self.outbox: list[dict] = []
        self.fail = False

    def send(self, to: str, subject: str, body: str) -> None:
        if self.fail:
            raise ConnectionError("simulated SMTP outage")
        self.outbox.append({"to": to, "subject": subject, "body": body})


_memory = MemoryEmailSender()


def memory_sender() -> MemoryEmailSender:
    return _memory


def get_email_sender() -> EmailSender:
    return _memory if get_settings().email_backend == "memory" else SmtpEmailSender()


def deliver(
    db: Session,
    *,
    purpose: str,
    to: str,
    subject: str,
    body: str,
    subject_user_id: int | None = None,
    object_ref: str | None = None,
    missing_hash_value: str | None = None,
    attempt: int = 1,
) -> EmailLog:
    """Sends and logs one attempt. A failure is recorded, never raised."""
    status, error = "sent", None
    try:
        get_email_sender().send(to, subject, body)
    except Exception as exc:
        status, error = "failed", f"{type(exc).__name__}: {exc}"[:300]
        logger.warning("email send failed purpose=%s error=%s", purpose, type(exc).__name__)
    row = EmailLog(
        purpose=purpose,
        recipient=to,
        status=status,
        error=error,
        missing_hash=missing_hash_value,
        attempt=attempt,
        subject_user_id=subject_user_id,
        object_ref=object_ref,
    )
    db.add(row)
    return row


def notify_missing(
    user: User, object_label: str, object_ref: str, missing: list[MissingItem]
) -> bool:
    """Emails the user what to add, unless this exact list was already sent for this object.
    Runs in its own transaction: the request itself ends in a 422 and rolls back."""
    digest = missing_hash(missing)
    with independent_session() as db:
        last_sent = db.scalar(
            select(EmailLog.missing_hash)
            .where(
                EmailLog.purpose == "missing_attributes",
                EmailLog.subject_user_id == user.id,
                EmailLog.object_ref == object_ref,
                EmailLog.status == "sent",
            )
            .order_by(EmailLog.id.desc())
            .limit(1)
        )
        if last_sent == digest:
            return False
        subject, body = templates_fr.missing_attributes(object_label, object_ref, missing)
        deliver(
            db,
            purpose="missing_attributes",
            to=user.email,
            subject=subject,
            body=body,
            subject_user_id=user.id,
            object_ref=object_ref,
            missing_hash_value=digest,
        )
        return True


def deliver_after_commit(db: Session, **kwargs) -> None:
    """Queue one e-mail (send + email_log row) that goes out only if the transaction commits."""
    from app.services.hooks import after_commit

    def _send() -> None:
        with independent_session() as s:
            deliver(s, **kwargs)

    after_commit(db, _send)
