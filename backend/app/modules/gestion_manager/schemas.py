from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.text import normalize_name

Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _blank_to_none(v):
    if isinstance(v, str) and not v.strip():
        return None
    return v


class PositionIn(Strict):
    location: Text200 | None = None
    count: int | None = Field(default=None, ge=1, le=10000)

    _blank = field_validator("location", mode="before")(_blank_to_none)


class SkillIn(Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    category: Literal["must", "learnable", "nice"]
    level: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    years: int | None = Field(default=None, ge=0, le=60)

    _blank = field_validator("level", mode="before")(_blank_to_none)


class RequestFields(Strict):
    """Everything is optional while drafting; completeness is checked on submit."""

    title: Text200 | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    reason_details: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None
    ) = None
    start_date: date | None = None
    responsibilities: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=10000)] | None
    ) = None
    languages: list[Short] | None = Field(default=None, max_length=50)
    tools: list[Short] | None = Field(default=None, max_length=50)
    positions: list[PositionIn] | None = Field(default=None, max_length=50)
    skills: list[SkillIn] | None = Field(default=None, max_length=100)

    _blank = field_validator(
        "title", "reason", "reason_details", "responsibilities", mode="before"
    )(_blank_to_none)

    @model_validator(mode="after")
    def _no_duplicate_skills(self):
        if self.skills:
            seen = set()
            for s in self.skills:
                key = normalize_name(s.name)
                if key in seen:
                    raise ValueError("duplicate_skill")
                seen.add(key)
        return self


class RequestCreate(RequestFields):
    pass


class RequestUpdate(RequestFields):
    version: int = Field(ge=1)


class VersionOnly(Strict):
    version: int = Field(ge=1)


class CommentIn(Strict):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class ManagerRef(BaseModel):
    id: str
    full_name: str


class PositionOut(BaseModel):
    location: str | None
    count: int | None


class SkillOut(BaseModel):
    name: str
    category: str
    level: str | None
    years: int | None


class RequestOut(BaseModel):
    id: str
    manager: ManagerRef
    title: str | None
    reason: str | None
    reason_details: str | None
    start_date: date | None
    responsibilities: str | None
    languages: list[str]
    tools: list[str]
    positions: list[PositionOut]
    skills: list[SkillOut]
    status: str
    stage: int
    rejection_code: str | None
    rejection_text: str | None
    version: int
    created_at: datetime
    updated_at: datetime


class RequestPage(BaseModel):
    items: list[RequestOut]
    page: int
    page_size: int
    total: int


class CommentOut(BaseModel):
    id: str
    author: ManagerRef
    author_role: str
    kind: str
    body: str
    created_at: datetime


class VersionOut(BaseModel):
    version_no: int
    submitted_at: datetime
    author: ManagerRef
    snapshot: dict


class ChecklistStep(BaseModel):
    step: int
    code: str
    label_fr: str
    state: Literal["done", "current", "pending", "rejected"]


class HistoryEntry(BaseModel):
    from_status: str | None
    to_status: str
    at: datetime
    actor_id: str | None
    reason: str | None


class Tracking(BaseModel):
    status: str
    stage: int
    waiting_on: str | None
    checklist: list[ChecklistStep]
    history: list[HistoryEntry]
