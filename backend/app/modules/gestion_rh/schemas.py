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
