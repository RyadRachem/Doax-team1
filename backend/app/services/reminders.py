"""Dispatcher of automatic candidate reminders (run by cron: scripts/send_due_reminders.py).

Two steps so a reminder is never sent twice: due reminders are first claimed (status `sending`,
committed) after rechecking the interview, then sent one by one. A crash between the two leaves
`sending`, which is never retried automatically (like an `unknown` SMTP outcome).
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select

from app.core.database import independent_session
from app.core.security import utcnow
from app.models import Application, Candidate, Interview, InterviewReminder, JobPosting
from app.services.email import deliver
from app.services.workflow.engine import REMINDED_STATUSES, mark_reminder


@dataclass
class DispatchReport:
    sent: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    cancelled: list[str] = field(default_factory=list)


def _claim(now: datetime, limit: int) -> tuple[list[int], list[str]]:
    claimed, cancelled = [], []
    with independent_session() as db:
        rows = db.execute(
            select(InterviewReminder, Interview)
            .join(Interview, Interview.id == InterviewReminder.interview_id)
            .where(InterviewReminder.status == "scheduled", InterviewReminder.due_at <= now)
            .order_by(InterviewReminder.due_at, InterviewReminder.id)
            .limit(limit)
            .with_for_update(of=InterviewReminder, skip_locked=True)
        ).all()
        for r, iv in rows:
            # Recheck right before sending: same version, still invited or confirmed, future.
            if (
                iv.status not in REMINDED_STATUSES
                or iv.link_version != r.interview_link_version
                or iv.starts_at <= now
            ):
                mark_reminder(r, "cancelled", now, "stale_at_send_time")
                cancelled.append(r.public_id)
            else:
                mark_reminder(r, "sending", now)
                claimed.append(r.id)
    return claimed, cancelled


def _send_one(reminder_id: int, report: DispatchReport) -> None:
    # Imported here: the evaluator service imports the engine, which this module also uses.
    from app.modules.gestion_evaluateur_interne.service import _email_block, candidate_templates

    with independent_session() as db:
        r = db.get(InterviewReminder, reminder_id, with_for_update=True)
        iv = db.get(Interview, r.interview_id)
        cand, title = db.execute(
            select(Candidate, JobPosting.title)
            .join(Application, Application.candidate_id == Candidate.id)
            .join(JobPosting, JobPosting.id == Application.posting_id)
            .where(Application.id == iv.application_id)
        ).one()
        if not cand.email:
            mark_reminder(r, "failed", utcnow())
            report.failed.append(r.public_id)
            return
        subject, body = candidate_templates(db, iv).candidate_reminder(
            cand.full_name or "", title or "", _email_block(db, iv)
        )
        log = deliver(
            db,
            purpose="interview_reminder",
            to=cand.email,
            subject=subject,
            body=body,
            object_ref=r.public_id,
        )
        mark_reminder(r, log.status, utcnow())
        getattr(report, log.status).append(r.public_id)


def send_due_reminders(now: datetime | None = None, limit: int = 100) -> DispatchReport:
    now = now or utcnow()
    report = DispatchReport()
    claimed, report.cancelled = _claim(now, limit)
    for rid in claimed:
        _send_one(rid, report)
    return report
