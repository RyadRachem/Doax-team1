"""Scope handed to the agentic RAG before each search (agentic/GUARDRAILS.md).

The agent never decides what it may read: it calls this endpoint with the user's own token and
filters its vector store by `authorized_ids` before ranking. The answer is valid for 60 seconds.

Policy (decision D42):
- recruiter, request at stage 5 (screening) or 6 (shortlist): search_cvs and why_not over the
  undecided applications (received, screening) of an assigned request;
- internal evaluator, stage 7 (evaluation): why_not over the shortlisted applications;
- assessor, stage 7 (interview): why_not over the applications of the interviews where he holds
  an active row;
- manager and HR, and every other combination: no tool and no application.
Outside the user's scope the request does not exist (404).
"""

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.core.errors import AppError
from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.scope import CurrentScope
from app.models import (
    Application,
    EvaluationGrid,
    GridCriterion,
    Interview,
    JobPosting,
    RecruitmentRequest,
    RequestSkill,
    Role,
    User,
)
from app.modules.gestion_assesseurs.repository import mine as assessor_interviews
from app.modules.gestion_manager.repository import get_visible
from app.services.permissions import require_permission

router = APIRouter(tags=["agent"], dependencies=[Depends(get_current_user)])

TTL_SECONDS = 60
Stage = Literal["screening", "shortlist", "evaluation", "interview", "none"]
Tool = Literal["search_cvs", "why_not"]


class AgentAccessOut(BaseModel):
    request_id: str
    user_id: str
    role: str
    stage: Stage
    expires_at: int
    authorized_ids: list[str]
    allowed_skills: list[str]
    tools: list[Tool]


def _request_for_assessor(db, scope, public_id: str) -> RecruitmentRequest | None:
    return db.scalar(
        select(RecruitmentRequest)
        .join(JobPosting, JobPosting.request_id == RecruitmentRequest.id)
        .join(Application, Application.posting_id == JobPosting.id)
        .join(Interview, Interview.application_id == Application.id)
        .where(RecruitmentRequest.public_id == public_id, assessor_interviews(scope))
        .limit(1)
    )


def _application_ids(db, request_id: int, *where) -> list[str]:
    return list(
        db.scalars(
            select(Application.public_id)
            .join(JobPosting, JobPosting.id == Application.posting_id)
            .where(JobPosting.request_id == request_id, *where)
            .distinct()
            .order_by(Application.public_id)
        )
    )


def _allowed_skills(db, request_id: int) -> list[str]:
    names = set(db.scalars(select(RequestSkill.name).where(RequestSkill.request_id == request_id)))
    latest_grid = (
        select(EvaluationGrid.id)
        .where(EvaluationGrid.request_id == request_id)
        .order_by(EvaluationGrid.version_no.desc())
        .limit(1)
        .scalar_subquery()
    )
    names.update(
        db.scalars(select(GridCriterion.label).where(GridCriterion.grid_id == latest_grid))
    )
    return sorted(names, key=str.casefold)


@router.get("/requests/{request_id}/agent-access", response_model=AgentAccessOut)
def agent_access(
    request_id: str,
    user: Annotated[User, Depends(require_permission("agent.access"))],
    scope: CurrentScope,
    db: DbSession,
):
    """What the agent may read for this user on this request, right now."""
    if scope.role == Role.ASSESSOR:
        req = _request_for_assessor(db, scope, request_id)
    else:
        req = get_visible(db, scope, request_id)
    if req is None:
        raise AppError(404, "not_found", "Request not found.")

    stage: str = "none"
    tools: list[str] = []
    ids: list[str] = []
    if req.status == "approved":
        if scope.role == Role.RECRUITER and req.stage in (5, 6):
            stage = "screening" if req.stage == 5 else "shortlist"
            tools = ["search_cvs", "why_not"]
            ids = _application_ids(db, req.id, Application.status.in_(("received", "screening")))
        elif scope.role == Role.INTERNAL_EVALUATOR and req.stage == 7:
            stage, tools = "evaluation", ["why_not"]
            ids = _application_ids(db, req.id, Application.status == "shortlisted")
        elif scope.role == Role.ASSESSOR and req.stage == 7:
            stage, tools = "interview", ["why_not"]
            ids = _application_ids(
                db,
                req.id,
                Application.id.in_(
                    select(Interview.application_id).where(assessor_interviews(scope))
                ),
            )
    if not ids:
        tools = []  # nothing to read: no tool either (fail closed)

    return AgentAccessOut(
        request_id=req.public_id,
        user_id=user.public_id,
        role=scope.role.value,
        stage=stage,
        expires_at=int(time.time()) + TTL_SECONDS,
        authorized_ids=ids,
        allowed_skills=_allowed_skills(db, req.id) if tools else [],
        tools=tools,
    )
