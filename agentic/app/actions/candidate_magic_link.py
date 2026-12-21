"""Signed magic-link tokens & AI-assisted candidate reschedule (zero candidate login)."""

from datetime import UTC, date, datetime, time, timedelta
import hashlib
import hmac
import json
import os
import re
from base64 import urlsafe_b64decode, urlsafe_b64encode

from app.actions.base import ActionSpec, PrepareResult
from app.actions.schedule_delivery import notify_after_change
from app.core.exceptions import StaleDataError
from app.core.permissions import Role, UserContext
from app.scheduling.availability import Calendar, working_days
from app.schemas.actions import ActionResultCard, ActionStatus, CardRow, PendingAction, PendingActionCard
from app.schemas.scheduling import (
    ChangeKind,
    Interview,
    InterviewSnapshot,
    RescheduleChange,
    ReschedulePlan,
)
from app.tools.backend_client import BackendClient, HttpBackendClient
from app.actions.stage7 import Stage7, ZONE, email
from app.scheduling.availability import within_working_hours
from app.scheduling.preferences import Preference, preference
import secrets

_DEMO_SECRET = secrets.token_bytes(32)


def _secret() -> bytes:
    value = os.environ.get("CANDIDATE_LINK_SECRET","").encode()
    if value and len(value)<32:
        raise ValueError("Candidate link secret must be at least 32 bytes.")
    return value or _DEMO_SECRET


def create_magic_token(interview_id: str, application_id: str, *, ttl_days: int = 14,
                       purpose="request", version=None) -> str:
    exp = int((datetime.now(UTC) + timedelta(days=ttl_days)).timestamp())
    payload = json.dumps(dict(iid=interview_id,aid=application_id,exp=exp,purpose=purpose,
                              version=version),separators=(",", ":")).encode("utf-8")
    b64 = urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_magic_token(token: str) -> dict | None:
    if not isinstance(token,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,1500}\.[a-f0-9]{64}",token):
        return None
    b64, sig = token.split(".", 1)
    expected = hmac.new(_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    padded = b64 + "=" * (-len(b64) % 4)
    try:
        data = json.loads(urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception:
        return None
    if int(data.get("exp", 0)) <= int(datetime.now(UTC).timestamp()):
        return None
    return data


def links(iid,aid,version=None):
    base = os.getenv("CANDIDATE_PUBLIC_URL","http://localhost:8001").rstrip("/")
    confirm = create_magic_token(iid,aid,purpose="confirm",version=version)
    request = create_magic_token(iid,aid,purpose="request",version=version)
    return {"confirm_url":f"{base}/public/interviews/{confirm}/confirm",
            "reschedule_url":f"{base}/public/interviews/{request}/reschedule-request"}


def draft(iv,kind,start=None,*,send=False,section=False):
    lang = iv.candidate_language
    version = iv.version if kind=="clarify" else iv.version+1
    urls = links(iv.interview_id,iv.application_id,version) if send else {
        "confirm_url":"[confirm]", "reschedule_url":"[request]"}
    if not start:
        urls.pop("confirm_url")
    info = dict(candidate={"full_name":iv.candidate_label},starts_at=iv.start.replace(tzinfo=ZONE).isoformat(),type=iv.type,
                location=getattr(iv,"location",None),
                preparation=getattr(iv,"preparation",None),duration_minutes=int((iv.end-iv.start).total_seconds()/60))
    body = email(info,start.replace(tzinfo=ZONE) if start else None,kind,lang,
                 urls.get("confirm_url"),urls["reschedule_url"],section=section)
    return dict(candidate_id=iv.application_id,name=iv.candidate_label,language=lang,kind="schedule_change",
                subject="Interview update" if lang=="en" else "Votre entretien",body=body,**urls)


def parse_requested_datetime(text: str, *, reference_date: date) -> datetime | None:
    pref = preference(text, reference_date)
    if pref and pref.day and pref.at and not pref.period:
        return datetime.combine(pref.day, pref.at)
    return None


def find_candidate_slot(interview: Interview, requested_start: datetime, calendar: Calendar,
                        pref: Preference | None = None) -> tuple[datetime, datetime] | None:
    duration = interview.end - interview.start
    assessor_ids = [s.assessor_id for s in interview.assessors]

    flexible = pref is not None and (bool(pref.period) or pref.excluded is not None)

    def _slot_ok(start: datetime, end: datetime) -> bool:
        return (
            (not flexible or pref.matches(start,end))
            and start != interview.start and within_working_hours(start,end)
            and calendar.candidate_free(interview.application_id, start, end, ignore=interview.interview_id)
            and all(calendar.assessor_free(aid, start, end, ignore=interview.interview_id) for aid in assessor_ids)
        )

    if not flexible and _slot_ok(requested_start, requested_start + duration):
        return requested_start, requested_start + duration
    for day in working_days(requested_start.date(), 5):
        for minute in range(9*60, 17*60, 30):
            start = datetime.combine(day, time(*divmod(minute,60)))
            end = start + duration
            if start >= requested_start and _slot_ok(start, end):
                return start, end
    return None


class CandidateRescheduleRequest(ActionSpec):
    action_type = "candidate_reschedule_request"
    title = "Reprogrammer à la demande du candidat"
    allowed_roles = {Role.recruiter, Role.internal_evaluator}
    required = ["interview_id", "requested_message"]
    slot_descriptions = {
        "interview_id": "identifiant de l'entretien",
        "requested_message": "message du candidat (date/heure souhaitée)",
    }

    def clean(self, params):
        # Pin relative dates at intake. Only calendar vocabulary enters pending state.
        if params.get("requested_message"):
            pref = preference(str(params["requested_message"]), datetime.now(ZONE).date())
            params = dict(params, requested_message=pref.canonical() if pref else "clarify")
        return params, None

    def prepare(self, params: dict, user: UserContext, backend: BackendClient) -> PrepareResult:
        if isinstance(backend,HttpBackendClient):
            return Stage7(backend,user).candidate(params)
        interview_id = str(params.get("interview_id") or "").strip()
        msg = str(params.get("requested_message") or "").strip()
        interviews = backend.get_interviews(user)
        target = next((i for i in interviews if i.interview_id == interview_id), None)
        if target is None:
            return PrepareResult("not_found", f"Entretien {interview_id} introuvable.")

        if target.recruitment_id not in backend.get_assignments(user):
            return PrepareResult("blocked","Entretien non accessible.")
        now = datetime.now(ZONE).replace(tzinfo=None)
        pref = preference(msg, now.date())
        chosen = None
        if pref and not pref.expired(now) and target.assessors:
            requested_dt = pref.earliest(now)
            calendar = Calendar(interviews, backend.get_unavailability(user))
            chosen = find_candidate_slot(target, requested_dt, calendar, pref)
        if not chosen:
            message = draft(target,"clarify")
            summary = "Clarification requise. Aucun déplacement. " + (pref.canonical() if pref else "")
            card = PendingActionCard(action_id="",action_type=self.action_type,title=self.title,
                summary=summary,rows=[CardRow(label=target.candidate_label,kind="clarify",
                    before=f"{target.start:%Y-%m-%d %H:%M} · Africa/Algiers",note=message["body"])],
                status=ActionStatus.awaiting_confirmation,confirm_url="",cancel_url="")
            return PrepareResult("ready",summary,preview={"clarify":target.interview_id,
                "version":target.version,"body":message["body"]},card=card)

        assessors = backend.get_assessors(user)
        names = {a.assessor_id: a.name for a in assessors}
        new_start, new_end = chosen
        assessor_names = [names.get(s.assessor_id, s.assessor_id) for s in target.assessors]
        before = InterviewSnapshot(start=target.start, end=target.end, assessor_names=assessor_names)
        after = InterviewSnapshot(start=new_start, end=new_end, assessor_names=assessor_names)
        change = RescheduleChange(
            interview_id=target.interview_id,
            expected_version=target.version,
            application_id=target.application_id,
            candidate_label=target.candidate_label,
            candidate_language=target.candidate_language,
            candidate_confirmed=target.candidate_confirmed,
            withdrawn_assessor_id=target.assessors[0].assessor_id if target.assessors else "none",
            kind=ChangeKind.new_slot,
            before=before,
            after=after,
            explanation="Demande candidat",
        )
        plan = ReschedulePlan(
            assessor_id=change.withdrawn_assessor_id,
            assessor_name=before.assessor_names[0] if before.assessor_names else "Assessor",
            window_start=target.start,
            window_end=target.end,
            reason="candidate_request",
            changes=[change],
        )
        summary = f"{target.candidate_label} : déplacer vers {new_start:%Y-%m-%d %H:%M} et envoyer 1 email de confirmation."
        summary += " · Africa/Algiers"
        if pref.period or pref.excluded is not None:
            summary = f"Disponibilité indiquée ({pref.canonical()}). Proposition à vérifier. " + summary
        elif new_start != requested_dt:
            summary = f"Créneau demandé indisponible ({requested_dt:%Y-%m-%d %H:%M}). Alternative proposée. " + summary
        card = PendingActionCard(
            action_id="pending",
            action_type=self.action_type,
            title=self.title,
            summary=summary,
            status=ActionStatus.awaiting_confirmation,
            rows=[CardRow(
                label=target.candidate_label,
                before=f"{target.start:%Y-%m-%d %H:%M}",
                after=f"{new_start:%Y-%m-%d %H:%M}",
                kind="new_slot",
                note=", ".join(assessor_names) + "\n" + draft(target,"reschedule",new_start)["body"],
            )],
            warnings=["Démo · vérifier le lieu et les consignes de préparation."],
            effects=[
                "Libérer l'ancien créneau. Annulation du rappel non vérifiée en démo.",
                f"Envoyer 1 email ({target.candidate_language.upper()}) avec le nouveau créneau et la préparation",
            ],
            confirm_url="/actions/pending/confirm",
            cancel_url="/actions/pending/cancel",
        )
        return PrepareResult("ready", summary, preview=plan.model_dump(mode="json"), card=card)

    def execute(self, action: PendingAction, user: UserContext, backend: BackendClient
                ) -> tuple[dict, ActionResultCard]:
        if isinstance(backend,HttpBackendClient):
            return Stage7(backend,user).confirm(action)
        fresh = self.prepare(action.params,user,backend)
        if fresh.preview != action.preview or not fresh.card or fresh.card.rows != action.card.rows:
            raise StaleDataError("Planning modifié.")
        iv = next(i for i in backend.get_interviews(user) if i.interview_id == action.params["interview_id"])
        if "clarify" in action.preview:
            result = backend.send_candidate_messages(user,[draft(iv,"clarify",send=True)],idempotency_key=action.id)
            card = ActionResultCard(action_id=action.id,action_type=self.action_type,
                status=ActionStatus.executed,title=self.title,message="Démo · demande de précision enregistrée. Aucun déplacement.")
            return result,card
        plan = ReschedulePlan.model_validate(action.preview)
        change = plan.changes[0]
        new_slot = f"{change.after.start:%Y-%m-%d %H:%M}"
        msg_payload = [draft(iv,"reschedule",change.after.start,send=True)]
        reschedule_res = backend.apply_interview_changes(user,plan.changes,plan.reason,idempotency_key=action.id)
        email_res, delivery, notice = notify_after_change(backend,user,msg_payload,f"{action.id}:email")
        card = ActionResultCard(
            action_id=action.id,
            action_type=self.action_type,
            status=ActionStatus.executed,
            title="Entretien reprogrammé",
            message=f"{change.candidate_label} déplacé au {new_slot} (Africa/Algiers). {notice}",
            details=[f"Ancien créneau libéré : {change.before.start:%Y-%m-%d %H:%M}"],
        )
        return {"reschedule": reschedule_res, "email": email_res, "delivery": delivery}, card
