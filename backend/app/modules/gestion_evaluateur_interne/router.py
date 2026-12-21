from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.dependencies.scope import CurrentScope
from app.models import User
from app.modules.gestion_evaluateur_interne import service
from app.modules.gestion_evaluateur_interne.schemas import (
    AssessorOut,
    AssessorPage,
    AssessorSkillsUpdate,
    CheckOut,
    ConfirmOut,
    DashboardOut,
    InterviewCancel,
    InterviewOut,
    InterviewPage,
    InterviewPlan,
    InterviewUpdate,
    RemindOut,
    ReplanApplyIn,
    ReplanApplyOut,
    ReplanItemOut,
    SkillCreate,
    SkillOut,
    SlotOut,
    SlotsIn,
    SuggestionIn,
    SuggestionsOut,
)
from app.services import idempotency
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
    body: ReplanApplyIn, actor: allowed("interview.replan"), scope: CurrentScope, db: DbSession
):
    """Applies every change in one transaction (or none). dry_run=true returns the before/after."""
    return service.apply_replanning(db, scope, actor, body)


# ---- candidate (no account: token from the invitation e-mail) ----


@public_router.post("/candidate/{token}/confirm-interview", response_model=ConfirmOut)
def confirm_interview(token: Annotated[str, Path(min_length=20, max_length=200)], db: DbSession):
    iv = service.confirm_by_token(db, token)
    return ConfirmOut(
        status=iv.status, starts_at=iv.starts_at, ends_at=iv.ends_at, location=iv.location
    )
