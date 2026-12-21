from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.dependencies.scope import CurrentScope
from app.models import User
from app.modules.gestion_evaluateur_interne import candidate_links, service
from app.modules.gestion_evaluateur_interne.schemas import (
    AssessorOut,
    AssessorPage,
    AssessorSkillsUpdate,
    CandidateMessageBatchIn,
    CandidateMessageOut,
    CandidateMessageRetryIn,
    ChangeRequestAck,
    ChangeRequestIn,
    CheckOut,
    ConfirmOut,
    DashboardOut,
    InterviewCancel,
    InterviewOut,
    InterviewPage,
    InterviewPlan,
    InterviewUpdate,
    LinkViewOut,
    RemindOut,
    ReplanApplyIn,
    ReplanApplyOut,
    ReplanItemOut,
    RescheduleRequestOut,
    RescheduleResolveIn,
    SkillCreate,
    SkillOut,
    SlotOut,
    SlotsIn,
    SuggestionIn,
    SuggestionsOut,
)
from app.services import idempotency
from app.services import messages as messages_service
from app.services.idempotency import OptionalKey
from app.services.permissions import require_permission


def allowed(action: str):
    return Annotated[User, Depends(require_permission(action))]


router = APIRouter(
    prefix="/evaluation",
    tags=["gestion_evaluateur_interne"],
    dependencies=[Depends(get_current_user)],
)
public_router = APIRouter(prefix="/public", tags=["gestion_evaluateur_interne"])

InterviewStatus = Literal[
    "proposed", "invited", "confirmed", "held", "evaluated", "to_reschedule", "cancelled"
]
Ref = Annotated[str, Path(min_length=1, max_length=40)]


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(_: allowed("evaluation.dashboard"), scope: CurrentScope, db: DbSession):
    return service.dashboard(db, scope)


# ---- skills and assessors ----


@router.get("/skills", response_model=list[SkillOut])
def list_skills(_: allowed("skill.read"), db: DbSession):
    return service.list_skills(db)


@router.post("/skills", response_model=SkillOut, status_code=201)
def create_skill(body: SkillCreate, actor: allowed("skill.manage"), db: DbSession):
    return service.create_skill(db, actor, body)


@router.get("/assessors", response_model=AssessorPage)
def list_assessors(
    _: allowed("assessor.directory"),
    db: DbSession,
    page: PageParams,
    q: Annotated[str | None, Query(max_length=100)] = None,
    skill_id: Annotated[str | None, Query(max_length=40)] = None,
):
    return service.list_assessors(db, page, q, skill_id)


@router.put("/assessors/{assessor_id}/skills", response_model=AssessorOut)
def update_assessor_skills(
    assessor_id: Ref,
    body: AssessorSkillsUpdate,
    actor: allowed("assessor.edit_skills"),
    db: DbSession,
):
    return service.update_assessor_skills(db, actor, assessor_id, body)


# ---- planning helpers ----


@router.post("/suggestions", response_model=SuggestionsOut)
def suggestions(
    body: SuggestionIn, _: allowed("interview.plan"), scope: CurrentScope, db: DbSession
):
    """Eligible assessors for one skill and slot, ranked, with the reasons."""
    return service.suggestions(db, scope, body)


@router.post("/slots", response_model=list[SlotOut])
def slots(body: SlotsIn, _: allowed("interview.plan"), scope: CurrentScope, db: DbSession):
    """Next slots free for every selected assessor (and the candidate), in working hours."""
    return service.slots(db, scope, body)


@router.post("/applications/{application_id}/interviews/check", response_model=CheckOut)
def check_interview(
    application_id: Ref,
    body: InterviewPlan,
    _: allowed("interview.plan"),
    scope: CurrentScope,
    db: DbSession,
):
    """Live conflict check, nothing is saved."""
    return service.check_plan(db, scope, application_id, body)


@router.post(
    "/applications/{application_id}/interviews", response_model=InterviewOut, status_code=201
)
def plan_interview(
    application_id: Ref,
    body: InterviewPlan,
    actor: allowed("interview.plan"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    return idempotency.run(
        db,
        user_id=actor.id,
        key=key,
        endpoint="POST /evaluation/applications/{id}/interviews",
        payload={"application_id": application_id, "body": body.model_dump(mode="json")},
        work=lambda: service.plan_interview(db, scope, actor, application_id, body),
        status_code=201,
    )


# ---- interviews ----


@router.get("/interviews", response_model=InterviewPage)
def list_interviews(
    _: allowed("interview.read"),
    scope: CurrentScope,
    db: DbSession,
    page: PageParams,
    status: Annotated[list[InterviewStatus] | None, Query()] = None,
    assessor_id: Annotated[str | None, Query(max_length=40)] = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: Literal["starts_at", "-starts_at", "status"] = "starts_at",
):
    return service.list_interviews(
        db,
        scope,
        page,
        status=status,
        assessor_id=assessor_id,
        date_from=date_from,
        date_to=date_to,
        q=q,
        sort=sort,
    )


@router.get("/interviews/{interview_id}", response_model=InterviewOut)
def get_interview(
    interview_id: Ref, _: allowed("interview.read"), scope: CurrentScope, db: DbSession
):
    return service.get_interview(db, scope, interview_id)


@router.patch("/interviews/{interview_id}", response_model=InterviewOut)
def update_interview(
    interview_id: Ref,
    body: InterviewUpdate,
    actor: allowed("interview.modify"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    return idempotency.run(
        db,
        user_id=actor.id,
        key=key,
        endpoint="PATCH /evaluation/interviews/{id}",
        payload={"interview_id": interview_id, "body": body.model_dump(mode="json")},
        work=lambda: service.update_interview(db, scope, actor, interview_id, body),
    )


@router.post("/interviews/{interview_id}/cancel", response_model=InterviewOut)
def cancel_interview(
    interview_id: Ref,
    body: InterviewCancel,
    actor: allowed("interview.modify"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    return idempotency.run(
        db,
        user_id=actor.id,
        key=key,
        endpoint="POST /evaluation/interviews/{id}/cancel",
        payload={"interview_id": interview_id, "body": body.model_dump(mode="json")},
        work=lambda: service.cancel_interview(db, scope, actor, interview_id, body),
    )


@router.post("/interviews/{interview_id}/remind", response_model=RemindOut)
def remind(
    interview_id: Ref,
    actor: allowed("evaluation.remind"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    return idempotency.run(
        db,
        user_id=actor.id,
        key=key,
        endpoint="POST /evaluation/interviews/{id}/remind",
        payload={"interview_id": interview_id},
        work=lambda: RemindOut(reminded=service.remind(db, scope, actor, interview_id)),
    )


# ---- replanning ----


@router.get("/replanning", response_model=list[ReplanItemOut])
def replanning_queue(_: allowed("interview.replan"), scope: CurrentScope, db: DbSession):
    """Interviews to replan after a withdrawal, with replacement suggestions on the same slot."""
    return service.replanning_queue(db, scope)


@router.post("/replanning/apply", response_model=ReplanApplyOut)
def apply_replanning(
    body: ReplanApplyIn,
    actor: allowed("interview.replan"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    """Applies every change in one transaction (or none). dry_run=true returns the before/after."""
    if body.dry_run:
        return service.apply_replanning(db, scope, actor, body)
    op_key = key or (body.approval.pending_action_id if body.approval else None)
    return idempotency.run(
        db,
        user_id=actor.id,
        key=op_key,
        endpoint="POST /evaluation/replanning/apply",
        payload=body.model_dump(mode="json"),
        work=lambda: service.apply_replanning(db, scope, actor, body),
    )


# ---- candidate (no account: token from the invitation e-mail) ----


@public_router.post("/candidate/{token}/confirm-interview", response_model=ConfirmOut)
def confirm_interview(token: Annotated[str, Path(min_length=20, max_length=200)], db: DbSession):
    iv = service.confirm_by_token(db, token)
    return ConfirmOut(
        status=iv.status, starts_at=iv.starts_at, ends_at=iv.ends_at, location=iv.location
    )


# ---- signed candidate links (no account: the link is the credential) ----

LinkToken = Annotated[str, Path(min_length=40, max_length=600)]


@public_router.get("/interview-links/{token}", response_model=LinkViewOut)
def open_link(token: LinkToken, db: DbSession):
    """Displays the interview. Never changes anything (e-mail scanners open links)."""
    return candidate_links.view(db, token)


@public_router.post("/interview-links/{token}/confirm", response_model=ConfirmOut)
def confirm_by_link(token: LinkToken, db: DbSession):
    """ "Confirm my slot" button."""
    iv = candidate_links.confirm(db, token)
    return ConfirmOut(
        status=iv.status, starts_at=iv.starts_at, ends_at=iv.ends_at, location=iv.location
    )


@public_router.post(
    "/interview-links/{token}/request-change", response_model=ChangeRequestAck, status_code=201
)
def request_change_by_link(token: LinkToken, body: ChangeRequestIn, db: DbSession):
    """ "Request another time" button: stored for the evaluator; the interview is unchanged."""
    return candidate_links.request_change(db, token, body)


# ---- reschedule requests (evaluator, and the agent with his token) ----


@router.get("/reschedule-requests", response_model=list[RescheduleRequestOut])
def list_reschedule_requests(
    _: allowed("reschedule_request.read"),
    scope: CurrentScope,
    db: DbSession,
    status: Literal["open", "resolved", "all"] = "open",
):
    return candidate_links.list_requests(db, scope, status)


@router.get("/reschedule-requests/{request_id}", response_model=RescheduleRequestOut)
def get_reschedule_request(
    request_id: Ref, _: allowed("reschedule_request.read"), scope: CurrentScope, db: DbSession
):
    return candidate_links.get_request(db, scope, request_id)


@router.post("/reschedule-requests/{request_id}/resolve", response_model=RescheduleRequestOut)
def resolve_reschedule_request(
    request_id: Ref,
    body: RescheduleResolveIn,
    actor: allowed("reschedule_request.resolve"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    return idempotency.run(
        db,
        user_id=actor.id,
        key=key,
        endpoint="POST /evaluation/reschedule-requests/{id}/resolve",
        payload={"request_id": request_id, "body": body.model_dump(mode="json")},
        work=lambda: candidate_links.resolve(db, scope, actor, request_id, body),
    )


# ---- approved candidate messages (clarifications, availability requests, delivery status) ----


@router.post("/candidate-messages", response_model=list[CandidateMessageOut], status_code=201)
def send_candidate_messages(
    body: CandidateMessageBatchIn,
    actor: allowed("candidate_message.send"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    """Sends human-approved candidate emails (e.g. clarification or availability request)
    without changing any interview slot."""
    op_key = key or body.approval.pending_action_id

    def _work():
        digest = messages_service.verify_approval(
            actor, body.approval, body.messages, header_key=key
        )
        rows = messages_service.queue_approved_messages(
            db, scope, actor, body.approval, body.messages, content_sha256=digest
        )
        return [CandidateMessageOut(**d) for d in messages_service.describe_messages(db, rows)]

    return idempotency.run(
        db,
        user_id=actor.id,
        key=op_key,
        endpoint="POST /evaluation/candidate-messages",
        payload=body.model_dump(mode="json"),
        work=_work,
        status_code=201,
    )


@router.get("/candidate-messages", response_model=list[CandidateMessageOut])
def list_candidate_messages(
    _: allowed("candidate_message.read"),
    scope: CurrentScope,
    db: DbSession,
    status: Literal["queued", "sent", "failed", "unknown"] | None = None,
    operation_key: Annotated[str | None, Query(max_length=100)] = None,
    interview_id: Annotated[str | None, Query(max_length=40)] = None,
):
    return messages_service.list_messages(
        db, scope, status=status, operation_key=operation_key, interview_id=interview_id
    )


@router.get("/candidate-messages/{message_id}", response_model=CandidateMessageOut)
def get_candidate_message(
    message_id: Ref,
    _: allowed("candidate_message.read"),
    scope: CurrentScope,
    db: DbSession,
):
    return messages_service.get_message(db, scope, message_id)


@router.post("/candidate-messages/{message_id}/retry", response_model=CandidateMessageOut)
def retry_candidate_message(
    message_id: Ref,
    body: CandidateMessageRetryIn,
    actor: allowed("candidate_message.retry"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    """Retries a failed email (or an unknown one only when confirm_unknown_resend=true) without
    repeating the scheduling operation."""
    return idempotency.run(
        db,
        user_id=actor.id,
        key=key,
        endpoint="POST /evaluation/candidate-messages/{id}/retry",
        payload={"message_id": message_id, "body": body.model_dump(mode="json")},
        work=lambda: CandidateMessageOut(
            **messages_service.retry_message(
                db,
                scope,
                actor,
                message_id,
                confirm_unknown_resend=body.confirm_unknown_resend,
            )
        ),
    )
