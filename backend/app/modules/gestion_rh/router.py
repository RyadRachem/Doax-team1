from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.models import Role, User
from app.modules.gestion_rh import repository as repo
from app.modules.gestion_rh import service
from app.modules.gestion_rh.schemas import UserCreate, UserCreated, UserOut, UserPage, UserUpdate
from app.services.permissions import require_permission

HrUser = Annotated[User, Depends(require_permission("user.manage"))]

router = APIRouter(
    prefix="/users", tags=["gestion_rh"], dependencies=[Depends(require_permission("user.manage"))]
)


def to_out(u: User) -> UserOut:
    return UserOut(
        id=u.public_id,
        full_name=u.full_name,
        email=u.email,
        role=u.role.value,
        is_active=u.is_active,
        must_change_password=u.must_change_password,
        version=u.version,
    )


@router.post("", response_model=UserCreated, status_code=201)
def create_user(body: UserCreate, actor: HrUser, db: DbSession):
    user, temp = service.create_user(db, actor, body)
    return UserCreated(**to_out(user).model_dump(), temporary_password=temp)


@router.get("", response_model=UserPage)
def list_users(
    db: DbSession,
    page: PageParams,
    role: Annotated[Role | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
):
    rows, total = repo.list_users(db, page, role, is_active)
    return UserPage(
        items=[to_out(u) for u in rows], page=page.page, page_size=page.page_size, total=total
    )


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: str, db: DbSession):
    return to_out(service.get_user(db, user_id))


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: str, body: UserUpdate, actor: HrUser, db: DbSession):
    return to_out(service.update_user(db, actor, user_id, body))
