from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.scope import CurrentScope
from app.models import JobPosting, RecruitmentRequest, SearchStrategy, User
from app.modules.gestion_recruteur import repository as repo
from app.modules.gestion_recruteur import service
from app.modules.gestion_recruteur.schemas import (
    ChannelOut,
    PostingOut,
    PostingUpdate,
    PostingVersionOut,
    ReturnIn,
    StrategyOut,
    StrategyUpdate,
    VersionOnly,
)
from app.services.permissions import require_permission

Recruiter = Annotated[User, Depends(require_permission("posting.write"))]
Hr = Annotated[User, Depends(require_permission("posting.review"))]
Readers = Annotated[User, Depends(require_permission("posting.read"))]

router = APIRouter(
    prefix="/requests", tags=["gestion_recruteur"], dependencies=[Depends(get_current_user)]
)


def posting_out(req: RecruitmentRequest, p: JobPosting) -> PostingOut:
    return PostingOut(
        id=p.public_id,
        request_id=req.public_id,
        status=p.status,
        title=p.title,
        responsibilities=p.responsibilities,
        work_location=p.work_location,
        qualifications=p.qualifications,
        employment_terms=p.employment_terms,
        required_documents=list(p.required_documents or []),
        review_comment=p.review_comment,
        version=p.version,
        updated_at=p.updated_at,
    )


def strategy_out(req: RecruitmentRequest, s: SearchStrategy) -> StrategyOut:
    return StrategyOut(
        id=s.public_id,
        request_id=req.public_id,
        status=s.status,
        channels=[ChannelOut(**c) for c in s.channels],
        review_comment=s.review_comment,
        version=s.version,
        updated_at=s.updated_at,
    )


# ---- posting ----


@router.post("/{request_id}/posting", response_model=PostingOut, status_code=201)
def create_posting(request_id: str, actor: Recruiter, scope: CurrentScope, db: DbSession):
    return posting_out(*service.create_posting(db, scope, actor, request_id))


@router.get("/{request_id}/posting", response_model=PostingOut)
def get_posting(request_id: str, _: Readers, scope: CurrentScope, db: DbSession):
    return posting_out(*service.get_posting(db, scope, request_id))


@router.patch("/{request_id}/posting", response_model=PostingOut)
def update_posting(
    request_id: str, body: PostingUpdate, actor: Recruiter, scope: CurrentScope, db: DbSession
):
    return posting_out(*service.update_posting(db, scope, actor, request_id, body))


@router.post("/{request_id}/posting/submit", response_model=PostingOut)
def submit_posting(
    request_id: str, body: VersionOnly, actor: Recruiter, scope: CurrentScope, db: DbSession
):
    return posting_out(*service.submit_posting(db, scope, actor, request_id, body.version))


@router.post("/{request_id}/posting/approve", response_model=PostingOut)
def approve_posting(
    request_id: str, body: VersionOnly, actor: Hr, scope: CurrentScope, db: DbSession
):
    return posting_out(
        *service.review_posting(db, scope, actor, request_id, body.version, "approve")
    )


@router.post("/{request_id}/posting/return", response_model=PostingOut)
def return_posting(request_id: str, body: ReturnIn, actor: Hr, scope: CurrentScope, db: DbSession):
    return posting_out(
        *service.review_posting(db, scope, actor, request_id, body.version, "return", body.comment)
    )


@router.get("/{request_id}/posting/versions", response_model=list[PostingVersionOut])
def posting_versions(request_id: str, _: Readers, scope: CurrentScope, db: DbSession):
    _req, posting = service.get_posting(db, scope, request_id)
    return [
        PostingVersionOut(version_no=v.version_no, submitted_at=v.created_at, snapshot=v.snapshot)
        for v in repo.posting_versions(db, posting.id)
    ]


# ---- strategy ----


@router.post("/{request_id}/strategy", response_model=StrategyOut, status_code=201)
def create_strategy(request_id: str, actor: Recruiter, scope: CurrentScope, db: DbSession):
    return strategy_out(*service.create_strategy(db, scope, actor, request_id))


@router.get("/{request_id}/strategy", response_model=StrategyOut)
def get_strategy(request_id: str, _: Readers, scope: CurrentScope, db: DbSession):
    return strategy_out(*service.get_strategy(db, scope, request_id))


@router.patch("/{request_id}/strategy", response_model=StrategyOut)
def update_strategy(
    request_id: str, body: StrategyUpdate, actor: Recruiter, scope: CurrentScope, db: DbSession
):
    return strategy_out(*service.update_strategy(db, scope, actor, request_id, body))


@router.post("/{request_id}/strategy/submit", response_model=StrategyOut)
def submit_strategy(
    request_id: str, body: VersionOnly, actor: Recruiter, scope: CurrentScope, db: DbSession
):
    return strategy_out(*service.submit_strategy(db, scope, actor, request_id, body.version))


@router.post("/{request_id}/strategy/approve", response_model=StrategyOut)
def approve_strategy(
    request_id: str, body: VersionOnly, actor: Hr, scope: CurrentScope, db: DbSession
):
    return strategy_out(
        *service.review_strategy(db, scope, actor, request_id, body.version, "approve")
    )


@router.post("/{request_id}/strategy/return", response_model=StrategyOut)
def return_strategy(request_id: str, body: ReturnIn, actor: Hr, scope: CurrentScope, db: DbSession):
    return strategy_out(
        *service.review_strategy(db, scope, actor, request_id, body.version, "return", body.comment)
    )


@router.post("/{request_id}/strategy/channels/{index}/done", response_model=StrategyOut)
def mark_channel_done(
    request_id: str,
    index: Annotated[int, Path(ge=0, le=29)],
    body: VersionOnly,
    actor: Recruiter,
    scope: CurrentScope,
    db: DbSession,
):
    return strategy_out(
        *service.mark_channel_done(db, scope, actor, request_id, index, body.version)
    )
