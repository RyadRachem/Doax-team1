import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Role

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _clean_email(v: str) -> str:
    v = v.strip().lower()
    if not _EMAIL.match(v):
        raise ValueError("invalid_email")
    return v


class UserCreate(Strict):
    full_name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    email: str = Field(max_length=254)
    role: Role
    temporary_password: str | None = Field(default=None, min_length=10, max_length=256)

    _email = field_validator("email")(_clean_email)


class UserUpdate(Strict):
    version: int = Field(ge=1)
    full_name: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    role: Role | None = None
    is_active: bool | None = None


class UserOut(BaseModel):
    id: str
    full_name: str
    email: str
    role: str
    is_active: bool
    must_change_password: bool
    version: int


class UserCreated(UserOut):
    temporary_password: str


class UserPage(BaseModel):
    items: list[UserOut]
    page: int
    page_size: int
    total: int


# ---- Request review (HR) ----
from datetime import datetime  # noqa: E402
from typing import Annotated, Literal  # noqa: E402

from pydantic import StringConstraints  # noqa: E402

from app.services.workflow.reasons import REQUEST_REJECTION_CODES  # noqa: E402

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class ApproveIn(Strict):
    version: int = Field(ge=1)


class ReturnIn(Strict):
    version: int = Field(ge=1)
    comment: NonBlank


RejectCode = Literal[REQUEST_REJECTION_CODES]  # type: ignore[valid-type]


class RejectIn(Strict):
    version: int = Field(ge=1)
    reason_code: RejectCode
    reason_text: NonBlank


# ---- Assignments ----
class AssignmentCreate(Strict):
    user_id: str = Field(min_length=1, max_length=40)
    request_id: str = Field(min_length=1, max_length=40)
    role_in_request: Literal["recruiter", "internal_evaluator"]
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class AssignmentUpdate(Strict):
    version: int = Field(ge=1)
    ends_at: datetime


class AssignmentOut(BaseModel):
    id: str
    user_id: str
    request_id: str
    role_in_request: str
    starts_at: datetime
    ends_at: datetime | None
    active: bool
    version: int


class AssignmentPage(BaseModel):
    items: list[AssignmentOut]
    page: int
    page_size: int
    total: int
