from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.scope import CurrentScope
from app.models import User
from app.modules.gestion_manager.router import to_out
from app.modules.gestion_manager.schemas import RequestOut
from app.modules.gestion_rh import review
from app.modules.gestion_rh.schemas import ApproveIn, RejectIn, ReturnIn
from app.services.permissions import require_permission

Hr = Annotated[User, Depends(require_permission("request.review"))]

router = APIRouter(
    prefix="/requests", tags=["gestion_rh"], dependencies=[Depends(get_current_user)]
)


@router.post("/{request_id}/review/approve", response_model=RequestOut)
def approve(request_id: str, body: ApproveIn, actor: Hr, scope: CurrentScope, db: DbSession):
    return to_out(review.approve(db, scope, actor, request_id, body), db)


@router.post("/{request_id}/review/return", response_model=RequestOut)
def return_request(request_id: str, body: ReturnIn, actor: Hr, scope: CurrentScope, db: DbSession):
    return to_out(review.return_for_clarification(db, scope, actor, request_id, body), db)


@router.post("/{request_id}/review/reject", response_model=RequestOut)
def reject(request_id: str, body: RejectIn, actor: Hr, scope: CurrentScope, db: DbSession):
    return to_out(review.reject(db, scope, actor, request_id, body), db)
