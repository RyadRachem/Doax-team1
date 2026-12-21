from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.dependencies.scope import CurrentScope
from app.models import User
from app.modules.gestion_rh import repository as repo
from app.modules.gestion_rh import service
from app.modules.gestion_rh.schemas import (
    AssignmentCreate,
    AssignmentOut,
    AssignmentPage,
    AssignmentUpdate,
)
from app.services.permissions import require_permission

Hr = Annotated[User, Depends(require_permission("assignment.manage"))]
AnyStaff = Annotated[User, Depends(get_current_user)]

router = APIRouter(
    prefix="/assignments", tags=["gestion_rh"], dependencies=[Depends(get_current_user)]
)


@router.post("", response_model=AssignmentOut, status_code=201)
def create_assignment(body: AssignmentCreate, actor: Hr, db: DbSession):
    return service.create_assignment(db, actor, body)


@router.get("", response_model=AssignmentPage)
def list_assignments(
    db: DbSession,
    scope: CurrentScope,
    page: PageParams,
    request_id: Annotated[str | None, Query(max_length=40)] = None,
    user_id: Annotated[str | None, Query(max_length=40)] = None,
):
    rows, total = repo.list_assignments(db, scope, page, request_id, user_id)
    return AssignmentPage(
        items=[service.assignment_out(a, rp, up) for a, rp, up in rows],
        page=page.page,
        page_size=page.page_size,
        total=total,
    )


@router.patch("/{assignment_id}", response_model=AssignmentOut)
def end_assignment(assignment_id: str, body: AssignmentUpdate, actor: Hr, db: DbSession):
    return service.end_assignment(db, actor, assignment_id, body)
