from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import AwareDatetime

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.scope import CurrentScope
from app.models import User
from app.modules.gestion_evaluateur_interne import proposals
from app.modules.gestion_evaluateur_interne.schemas import (
    AvailableAssessorOut,
    BusyBlockOut,
    InterviewOut,
    InterviewProposalIn,
)
from app.services import idempotency
from app.services.idempotency import OptionalKey
from app.services.permissions import require_permission
from app.services.retry import retry_on_deadlock


def allowed(action: str):
    return Annotated[User, Depends(require_permission(action))]


router = APIRouter(
    prefix="/evaluator",
    tags=["gestion_evaluateur_interne"],
    dependencies=[Depends(get_current_user)],
)
Ref = Annotated[str, Path(min_length=1, max_length=40)]


@router.get("/assessors/available", response_model=list[AvailableAssessorOut])
def available_assessors(
    _: allowed("assessor.find_available"),
    db: DbSession,
    start: AwareDatetime,
    end: AwareDatetime,
    skills: Annotated[str, Query(max_length=1000)] = "",
):
    """Assessors free on [start, end) holding at least one of the skills (comma-separated names,
    exact match after normalization). Sorted by number of matched skills, then name."""
    return proposals.available_assessors(db, start, end, skills.split(","))


@router.get("/assessors/{assessor_id}/calendar", response_model=list[BusyBlockOut])
def assessor_calendar(
    assessor_id: Ref,
    _: allowed("assessor.calendar_view"),
    db: DbSession,
    from_: Annotated[AwareDatetime, Query(alias="from")],
    to: AwareDatetime,
):
    """Busy blocks only (start, end, status): no candidate, no interview details."""
    return proposals.assessor_calendar(db, assessor_id, from_, to)


@router.post("/interviews", response_model=InterviewOut, status_code=201)
def propose_interview(
    body: InterviewProposalIn,
    me: allowed("interview.propose"),
    scope: CurrentScope,
    db: DbSession,
    key: OptionalKey = None,
):
    """Proposes an interview to its assessors (status proposed, answers pending)."""
    return retry_on_deadlock(
        db,
        lambda: idempotency.run(
            db,
            user_id=me.id,
            key=key,
            endpoint="POST /evaluator/interviews",
            payload=body.model_dump(mode="json"),
            work=lambda: proposals.propose(db, scope, me, body),
            status_code=201,
        ),
    )
