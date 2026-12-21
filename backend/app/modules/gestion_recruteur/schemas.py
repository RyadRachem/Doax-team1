from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models import DOCUMENT_TYPES


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


def _s(n: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=n)]


DocType = Literal[DOCUMENT_TYPES]  # type: ignore[valid-type]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class PostingFields(Strict):
    title: _s(200) | None = None
    responsibilities: _s(10000) | None = None
    work_location: _s(300) | None = None
    qualifications: _s(10000) | None = None
    employment_terms: _s(5000) | None = None
    required_documents: list[DocType] | None = Field(default=None, max_length=len(DOCUMENT_TYPES))

    _blank = field_validator(
        "title",
        "responsibilities",
        "work_location",
        "qualifications",
        "employment_terms",
        mode="before",
    )(_blank_to_none)

    @field_validator("required_documents")
    @classmethod
    def _unique(cls, v):
        if v is not None and len(set(v)) != len(v):
            raise ValueError("duplicate_document_type")
        return v


class PostingUpdate(PostingFields):
    version: int = Field(ge=1)


class VersionOnly(Strict):
    version: int = Field(ge=1)


class ReturnIn(Strict):
    version: int = Field(ge=1)
    comment: NonBlank


class PostingOut(BaseModel):
    id: str
    request_id: str
    status: str
    title: str | None
    responsibilities: str | None
    work_location: str | None
    qualifications: str | None
    employment_terms: str | None
    required_documents: list[str]
    review_comment: str | None
    version: int
    updated_at: datetime


class PostingVersionOut(BaseModel):
    version_no: int
    submitted_at: datetime
    snapshot: dict


class ChannelIn(Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    justification: _s(2000) | None = None

    _blank = field_validator("justification", mode="before")(_blank_to_none)


class StrategyUpdate(Strict):
    version: int = Field(ge=1)
    channels: list[ChannelIn] = Field(max_length=30)


class ChannelOut(BaseModel):
    name: str
    justification: str | None
    done_at: datetime | None


class StrategyOut(BaseModel):
    id: str
    request_id: str
    status: str
    channels: list[ChannelOut]
    review_comment: str | None
    version: int
    updated_at: datetime
