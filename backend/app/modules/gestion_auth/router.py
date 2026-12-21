from fastapi import APIRouter, Depends, Response

from app.dependencies.auth import CurrentUserAllowPending, get_current_user_allow_pending
from app.dependencies.db import DbSession
from app.modules.gestion_auth import service
from app.modules.gestion_auth.schemas import (
    ChangePasswordIn,
    LoginIn,
    LogoutIn,
    MeOut,
    RefreshIn,
    TokenOut,
)

# Open routes: credentials are the input.
public_router = APIRouter(prefix="/auth", tags=["gestion_auth"])
# Everything else needs a valid access token (a pending password change is tolerated here).
protected_router = APIRouter(
    prefix="/auth", tags=["gestion_auth"], dependencies=[Depends(get_current_user_allow_pending)]
)


@public_router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: DbSession):
    return service.login(db, body.email, body.password)


@public_router.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, db: DbSession):
    return service.refresh(db, body.refresh_token)


@protected_router.post("/logout", status_code=204)
def logout(body: LogoutIn, user: CurrentUserAllowPending, db: DbSession):
    service.logout(db, user, body.refresh_token)
    return Response(status_code=204)


@protected_router.post("/change-password", response_model=TokenOut)
def change_password(body: ChangePasswordIn, user: CurrentUserAllowPending, db: DbSession):
    return service.change_password(db, user, body.current_password, body.new_password)


@protected_router.get("/me", response_model=MeOut)
def me(user: CurrentUserAllowPending):
    return MeOut(
        id=user.public_id,
        full_name=user.full_name,
        email=user.email,
        role=user.role.value,
        must_change_password=user.must_change_password,
    )
