"""Automatic candidate reminders: scheduled 24 h before, replaced on reschedule, cancelled on
cancellation, rechecked and sent once by the dispatcher."""

from datetime import timedelta

from sqlalchemy import select, update

from app.core.database import new_session
from app.core.security import utcnow
from app.models import Interview, InterviewReminder
from app.services.reminders import send_due_reminders
from tests.stage7 import at, planned, w  # noqa: F401


def reminders(db, iv_id):
    db.expire_all()
    return list(
        db.scalars(
            select(InterviewReminder)
            .join(Interview, Interview.id == InterviewReminder.interview_id)
            .where(Interview.public_id == iv_id)
            .order_by(InterviewReminder.id)
        )
    )


def reschedule(client, w, iv, start):  # noqa: F811
    """Withdraw Amel, then move the interview to a new slot with Brahim (replanning)."""
    client.post(
        f"/assessor/interviews/{iv['id']}/withdraw", json={"reason": "Malade"}, headers=w.h["amel"]
    )
    version = client.get(f"/evaluation/interviews/{iv['id']}", headers=w.h["ie"]).json()["version"]
    from tests.stage7 import replan_body

    return client.post(
        "/evaluation/replanning/apply",
        json=replan_body(
            w,
            [
                {
                    "interview_id": iv["id"],
                    "version": version,
                    "option": "reschedule",
                    "starts_at": start.isoformat(),
                    "assignments": [{"skill_id": w.sid("archi"), "assessor_id": w.uid("brahim")}],
                }
            ],
            client,
        ),
        headers=w.h["ie"] | {"Idempotency-Key": f"resched-{iv['id']}"},
    )


def test_invitation_schedules_one_reminder_24h_before(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    [r] = reminders(db, iv["id"])
    assert r.status == "scheduled" and r.due_at == at(w.day, 10) - timedelta(hours=24)


def test_rescheduling_cancels_old_reminders_and_creates_new_ones(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    r = reschedule(client, w, iv, at(w.day2, 11))
    assert r.status_code == 200, r.text
    old, new = reminders(db, iv["id"])
    # cancelled as soon as the withdrawal flagged the interview to reschedule
    assert old.status == "cancelled" and old.cancel_reason == "interview_to_reschedule"
    assert new.status == "scheduled" and new.due_at == at(w.day2, 11) - timedelta(hours=24)
    assert new.interview_link_version > old.interview_link_version


def test_cancellation_cancels_the_reminder(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    client.post(
        f"/evaluation/interviews/{iv['id']}/cancel",
        json={"version": iv["version"], "reason": "Poste gelé"},
        headers=w.h["ie"],
    )
    [r] = reminders(db, iv["id"])
    assert r.status == "cancelled" and r.cancel_reason == "interview_cancelled"


def test_no_separate_reminder_less_than_24h_before(client, w, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    s = new_session()
    try:  # the interview is moved to start in 3 hours, then its details change
        soon = utcnow() + timedelta(hours=3)
        s.execute(
            update(Interview)
            .where(Interview.public_id == iv["id"])
            .values(starts_at=soon, ends_at=soon + timedelta(hours=1))
        )
        s.commit()
    finally:
        s.close()
    client.patch(
        f"/evaluation/interviews/{iv['id']}",
        json={"version": iv["version"], "location": "Salle Hoggar"},
        headers=w.h["ie"],
    )
    assert [r.status for r in reminders(db, iv["id"])] == ["cancelled"]


def test_dispatcher_sends_once_in_the_candidate_language(client, w, mail, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    mail.outbox.clear()
    due = at(w.day, 10) - timedelta(hours=24)
    report = send_due_reminders(now=due + timedelta(minutes=1))
    assert len(report.sent) == 1 and len(mail.outbox) == 1
    assert "rappel" in mail.outbox[0]["subject"]
    assert "/entretien/confirmer/" in mail.outbox[0]["body"]
    again = send_due_reminders(now=due + timedelta(minutes=2))
    assert again.sent == [] and len(mail.outbox) == 1
    [r] = reminders(db, iv["id"])
    assert r.status == "sent" and r.sent_at


def test_dispatcher_rechecks_the_interview_before_sending(client, w, mail, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    mail.outbox.clear()
    s = new_session()
    try:  # changed behind the scheduler's back: the stored reminder is for an older version
        s.execute(
            update(Interview)
            .where(Interview.public_id == iv["id"])
            .values(link_version=Interview.link_version + 1)
        )
        s.commit()
    finally:
        s.close()
    report = send_due_reminders(now=at(w.day, 10) - timedelta(hours=23))
    assert report.sent == [] and len(report.cancelled) == 1 and mail.outbox == []


def test_unknown_smtp_outcome_is_not_retried(client, w, mail, db):  # noqa: F811
    iv = planned(client, w, 0, at(w.day, 10), [("archi", "amel")])
    mail.outbox.clear()
    mail.unknown = True
    now = at(w.day, 10) - timedelta(hours=23)
    assert len(send_due_reminders(now=now).unknown) == 1
    mail.unknown = False
    assert send_due_reminders(now=now).sent == []
    assert [r.status for r in reminders(db, iv["id"])] == ["unknown"]
