from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.dependencies.scope import CurrentScope
from app.models import RecruitmentRequest, User
from app.modules.gestion_manager import repository as repo
from app.modules.gestion_manager import service
from app.modules.gestion_manager.schemas import (
    CommentIn,
    CommentOut,
    ManagerRef,
    PositionOut,
    RequestCreate,
    RequestOut,
    RequestPage,
    RequestUpdate,
    SkillOut,
    Tracking,
    VersionOnly,
    VersionOut,
)
from app.services.permissions import require_permission

Manager = Annotated[User, Depends(require_permission("request.author"))]
ManagerOrHr = Annotated[User, Depends(require_permission("request.follow"))]
Staff = Annotated[User, Depends(require_permission("request.read"))]
GridAuthor = Annotated[User, Depends(require_permission("grid.write"))]
GridReader = Annotated[User, Depends(require_permission("grid.versions"))]

router = APIRouter(
    prefix="/requests", tags=["gestion_manager"], dependencies=[Depends(get_current_user)]
)


def ref(u: User) -> ManagerRef:
    return ManagerRef(id=u.public_id, full_name=u.full_name)


def to_out(req: RecruitmentRequest, db) -> RequestOut:
    manager = db.get(User, req.manager_id)
    return RequestOut(
        id=req.public_id,
        manager=ref(manager),
        title=req.title,
        reason=req.reason,
        reason_details=req.reason_details,
        start_date=req.start_date,
        responsibilities=req.responsibilities,
        department=req.department,
        experience=req.experience,
        additional_info=req.additional_info,
        languages=list(req.languages or []),
        tools=list(req.tools or []),
        positions=[PositionOut(location=p.location, count=p.count) for p in req.positions],
        skills=[
            SkillOut(name=s.name, category=s.category, level=s.level, years=s.years)
            for s in req.skills
        ],
        status=req.status,
        stage=req.stage,
        rejection_code=req.rejection_code,
        rejection_text=req.rejection_text,
        closure_kind=req.closure_kind,
        closed_reason=req.closed_reason,
        closed_at=req.closed_at,
        version=req.version,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.post("", response_model=RequestOut, status_code=201)
def create_request(body: RequestCreate, actor: Manager, db: DbSession):
    return to_out(service.create_request(db, actor, body), db)


@router.get("", response_model=RequestPage)
def list_requests(
    db: DbSession,
    scope: CurrentScope,
    page: PageParams,
    _: Staff,
    status: Annotated[
        Literal["draft", "submitted", "approved", "returned", "rejected", "closed"] | None,
        Query(),
    ] = None,
    stage: Annotated[int | None, Query(ge=1, le=9)] = None,
    sort: Annotated[
        Literal["created_at", "-created_at", "updated_at", "-updated_at", "title", "start_date"],
        Query(),
    ] = "-created_at",
):
    rows, total = repo.list_visible(db, scope, page, status, stage, sort)
    return RequestPage(
        items=[to_out(r, db) for r in rows], page=page.page, page_size=page.page_size, total=total
    )


@router.get("/{request_id}", response_model=RequestOut)
def get_request(request_id: str, db: DbSession, scope: CurrentScope, _: Staff):
    return to_out(service.get_request(db, scope, request_id), db)


@router.patch("/{request_id}", response_model=RequestOut)
def update_request(
    request_id: str, body: RequestUpdate, actor: Manager, scope: CurrentScope, db: DbSession
):
    return to_out(service.update_request(db, scope, actor, request_id, body), db)


@router.post("/{request_id}/submit", response_model=RequestOut)
def submit_request(
    request_id: str, body: VersionOnly, actor: Manager, scope: CurrentScope, db: DbSession
):
    return to_out(service.submit_request(db, scope, actor, request_id, body.version), db)


@router.get("/{request_id}/versions", response_model=list[VersionOut])
def list_versions(request_id: str, db: DbSession, scope: CurrentScope, _: Staff):
    req = service.get_request(db, scope, request_id)
    return [
        VersionOut(
            version_no=v.version_no, submitted_at=v.created_at, author=ref(u), snapshot=v.snapshot
        )
        for v, u in repo.list_versions(db, req.id)
    ]


@router.get("/{request_id}/tracking", response_model=Tracking)
def get_tracking(request_id: str, db: DbSession, scope: CurrentScope, _: ManagerOrHr):
    return service.tracking(db, scope, request_id)


@router.get("/{request_id}/comments", response_model=list[CommentOut])
def list_comments(request_id: str, db: DbSession, scope: CurrentScope, _: ManagerOrHr):
    req = service.get_request(db, scope, request_id)
    return [
        CommentOut(
            id=c.public_id,
            author=ref(u),
            author_role=u.role.value,
            kind=c.kind,
            body=c.body,
            created_at=c.created_at,
            submission_no=c.submission_no,
        )
        for c, u in repo.list_comments(db, req.id)
    ]


@router.post("/{request_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    request_id: str, body: CommentIn, actor: ManagerOrHr, scope: CurrentScope, db: DbSession
):
    c = service.add_comment(db, scope, actor, request_id, body)
    return CommentOut(
        id=c.public_id,
        author=ref(actor),
        author_role=actor.role.value,
        kind=c.kind,
        body=c.body,
        created_at=c.created_at,
        submission_no=c.submission_no,
    )


# ---- Evaluation grid ----
from app.modules.gestion_manager import grid as grid_service  # noqa: E402
from app.modules.gestion_manager.schemas import GridIn, GridOut  # noqa: E402


@router.get("/{request_id}/grid", response_model=GridOut)
def get_grid(request_id: str, _: Staff, scope: CurrentScope, db: DbSession):
    req, g = grid_service.get_grid(db, scope, request_id)
    return grid_service.grid_out(db, req, g)


@router.get("/{request_id}/grid/versions", response_model=list[GridOut])
def grid_versions(request_id: str, _: GridReader, scope: CurrentScope, db: DbSession):
    req = service.get_request(db, scope, request_id)
    return [grid_service.grid_out(db, req, g) for g in grid_service.all_versions(db, req.id)]


@router.put("/{request_id}/grid", response_model=GridOut)
def save_grid(
    request_id: str, body: GridIn, actor: GridAuthor, scope: CurrentScope, db: DbSession
):
    req, g = grid_service.save_grid(db, scope, actor, request_id, body)
    return grid_service.grid_out(db, req, g)
