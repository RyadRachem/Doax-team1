"""SMTP outcomes: rejected vs unknown. An unknown outcome is flagged and never resent."""

import smtplib
from unittest import mock

import pytest

from app.core.database import new_session
from app.models import EmailLog
from app.services import email as email_service
from app.services.email import EmailOutcomeUnknown, EmailRejected, SmtpEmailSender, deliver


class FakeSMTP:
    """Stands in for smtplib.SMTP: no network, configurable failure point."""

    def __init__(self, fail_at=None, data_code=250):
        self.fail_at, self.data_code = fail_at, data_code

    def __call__(self, *a, **kw):
        if self.fail_at == "connect":
            raise ConnectionRefusedError()
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        return (250, b"ok")

    def mail(self, sender):
        return (250, b"ok")

    def rcpt(self, to):
        if self.fail_at == "rcpt":
            raise smtplib.SMTPRecipientsRefused({to: (550, b"no")})
        return (250, b"ok")

    def data(self, msg):
        if self.fail_at == "data_timeout":
            raise TimeoutError()
        if self.fail_at == "data_disconnect":
            raise smtplib.SMTPServerDisconnected()
        if self.fail_at == "data_refused":
            raise smtplib.SMTPDataError(554, b"rejected")
        return (self.data_code, b"queued")


@pytest.mark.parametrize(
    ("fail_at", "expected"),
    [
        ("connect", EmailRejected),
        ("rcpt", EmailRejected),
        ("data_refused", EmailRejected),
        ("data_timeout", EmailOutcomeUnknown),
        ("data_disconnect", EmailOutcomeUnknown),
    ],
)
def test_smtp_failure_points(fail_at, expected):
    with mock.patch.object(smtplib, "SMTP", FakeSMTP(fail_at)):
        with pytest.raises(expected):
            SmtpEmailSender().send("a@example.org", "s", "b")


def test_smtp_success():
    with mock.patch.object(smtplib, "SMTP", FakeSMTP()):
        SmtpEmailSender().send("a@example.org", "s", "b")


def test_unknown_outcome_is_logged_for_review(mail):
    mail.unknown = True
    db = new_session()
    try:
        row = deliver(db, purpose="test", to="a@example.org", subject="s", body="b")
        db.commit()
        assert row.status == "unknown" and "lost answer" in row.error
        assert db.query(EmailLog).filter_by(status="unknown").count() == 1
    finally:
        db.close()


def test_missing_list_is_not_resent_after_an_unknown_outcome(make_user, mail):
    from app.models import Role
    from app.services.missing import MissingItem

    user = make_user(Role.MANAGER)
    items = [MissingItem(field="title", code="missing", label_fr="Intitulé")]
    mail.unknown = True
    assert email_service.notify_missing(user, "demande", "req_x", items) is True
    mail.unknown = False
    assert email_service.notify_missing(user, "demande", "req_x", items) is False
    assert len(mail.outbox) == 1
