from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.core.errors import AppError
from app.dependencies.auth import get_current_user
from app.dependencies.db import DbSession
from app.dependencies.pagination import PageParams
from app.dependencies.scope import CurrentScope
from app.models import DOCUMENT_TYPES, User
from app.models.candidate import APPLICATION_STATUSES, CLASSIFICATIONS
from app.modules.gestion_candidatures import service
from app.modules.gestion_candidatures.repository import CvSearch
from app.modules.gestion_candidatures.schemas import (
    ApplicationCreate,
    ApplicationOut,
    ApplicationPage,
    ClassifyIn,
    DecisionIn,
    DocumentOut,
    OpinionAnswerIn,
    OpinionOut,
    OpinionRequestIn,
    PublicApplicationOut,
    PublicPostingOut,
    PublicPostingPage,
    StageOut,
    VersionOnly,
    WithdrawIn,
)
from app.services.permissions import require_permission


def _p(action: str):
    return Annotated[User, Depends(require_permission(action))]


router = APIRouter(tags=["gestion_recruteur"], dependencies=[Depends(get_current_user)])
public_router = APIRouter(prefix="/public", tags=["gestion_recruteur"])

DocType = Literal[DOCUMENT_TYPES]  # type: ignore[valid-type]
MAX_FILES = 8


def _read(upload: UploadFile) -> bytes:
    return upload.file.read()


# ---------------- stage 5: applications ----------------


@router.get("/requests/{request_id}/applications", response_model=ApplicationPage)
def list_applications(
    request_id: str,
    _: _p("application.read"),
    scope: CurrentScope,
    db: DbSession,
    page: PageParams,
    status: Annotated[Literal[APPLICATION_STATUSES] | None, Query()] = None,  # type: ignore[valid-type]
    classification: Annotated[Literal[CLASSIFICATIONS] | None, Query()] = None,  # type: ignore[valid-type]
    skill: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    technology: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    language: Annotated[str | None, Query(min_length=1, max_length=60)] = None,
    min_experience_months: Annotated[int | None, Query(ge=0, le=1200)] = None,
    q: Annotated[str | None, Query(min_length=2, max_length=200)] = None,
    sort: Literal["received_at", "-received_at", "-experience"] = "received_at",
):
    """Applications of one request. The CV filters search the latest imported CV profile
    (skills, technologies, languages, experience, evidence quotations, experience and project
    titles), never contact details; a skill or text search returns the cited passages."""
    cv = CvSearch(
        skill=skill.strip() if skill else None,
        technology=technology.strip() if technology else None,
        language=language.strip() if language else None,
        min_experience_months=min_experience_months,
        q=q.strip() if q else None,
        sort=sort,
    )
    return service.list_applications(db, scope, request_id, page, status, classification, cv)


@router.post("/requests/{request_id}/applications", response_model=ApplicationOut, status_code=201)
def create_application(
    request_id: str,
    body: ApplicationCreate,
    actor: _p("application.create"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.create_by_recruiter(db, scope, actor, request_id, body)


@router.get("/applications/{application_id}", response_model=ApplicationOut)
def get_application(
    application_id: str, _: _p("application.read"), scope: CurrentScope, db: DbSession
):
    return service.application_out(db, service.get_application(db, scope, application_id))


@router.patch("/applications/{application_id}/classification", response_model=ApplicationOut)
def classify(
    application_id: str,
    body: ClassifyIn,
    actor: _p("application.classify"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.classify(db, scope, actor, application_id, body)


@router.post(
    "/applications/{application_id}/documents", response_model=DocumentOut, status_code=201
)
def upload_document(
    application_id: str,
    actor: _p("document.upload"),
    scope: CurrentScope,
    db: DbSession,
    file: Annotated[UploadFile, File()],
    doc_type: Annotated[DocType, Form()] = "cv",
):
    return service.upload_document(
        db, scope, actor, application_id, doc_type, file.filename, _read(file)
    )


@router.get("/applications/{application_id}/documents/{document_id}/content")
def download_document(
    application_id: str,
    document_id: str,
    actor: _p("document.download"),
    scope: CurrentScope,
    db: DbSession,
):
    path, doc = service.document_file(db, scope, actor, application_id, document_id)
    return FileResponse(
        path,
        media_type=doc.content_type or "application/octet-stream",
        filename=doc.original_filename or f"{doc.public_id}{path.suffix}",
        content_disposition_type="attachment",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/applications/{application_id}/withdraw", response_model=ApplicationOut)
def withdraw_application(
    application_id: str,
    body: WithdrawIn,
    actor: _p("application.withdraw"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.withdraw(db, scope, actor, application_id, body.version, body.reason)


# ---------------- stage 6: preselection ----------------


@router.post("/requests/{request_id}/preselection/start", response_model=StageOut)
def start_preselection(
    request_id: str,
    body: VersionOnly,
    actor: _p("preselection.manage"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.start_preselection(db, scope, actor, request_id, body.version)


@router.post("/requests/{request_id}/preselection/complete", response_model=StageOut)
def complete_preselection(
    request_id: str,
    body: VersionOnly,
    actor: _p("preselection.manage"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.complete_preselection(db, scope, actor, request_id, body.version)


@router.post("/applications/{application_id}/shortlist", response_model=ApplicationOut)
def shortlist(
    application_id: str,
    body: DecisionIn,
    actor: _p("preselection.manage"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.decide(
        db, scope, actor, application_id, body.version, body.justification, "shortlisted"
    )


@router.post("/applications/{application_id}/reject", response_model=ApplicationOut)
def reject(
    application_id: str,
    body: DecisionIn,
    actor: _p("preselection.manage"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.decide(
        db, scope, actor, application_id, body.version, body.justification, "rejected"
    )


@router.post("/applications/{application_id}/reopen", response_model=ApplicationOut)
def reopen(
    application_id: str,
    body: DecisionIn,
    actor: _p("preselection.manage"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.decide(
        db, scope, actor, application_id, body.version, body.justification, "screening"
    )


# ---------------- stage 6: manager opinions ----------------


@router.post("/applications/{application_id}/opinions", response_model=OpinionOut, status_code=201)
def request_opinion(
    application_id: str,
    body: OpinionRequestIn,
    actor: _p("opinion.request"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.request_opinion(db, scope, actor, application_id, body.question)


@router.get("/opinions", response_model=list[OpinionOut])
def list_opinions(
    actor: _p("opinion.read"),
    scope: CurrentScope,
    db: DbSession,
    status: Annotated[Literal["requested", "given"] | None, Query()] = None,
):
    return service.list_opinions(db, scope, actor, status)


@router.post("/opinions/{opinion_id}/answer", response_model=OpinionOut)
def answer_opinion(
    opinion_id: str,
    body: OpinionAnswerIn,
    actor: _p("opinion.answer"),
    scope: CurrentScope,
    db: DbSession,
):
    return service.answer_opinion(db, scope, actor, opinion_id, body)


# ---------------- public: open postings and the application form ----------------


@public_router.get("/postings", response_model=PublicPostingPage)
def open_postings(db: DbSession, page: PageParams):
    items, total = service.list_open_postings(db, page)
    return PublicPostingPage(items=items, total=total, page=page.page, page_size=page.page_size)


@public_router.get("/postings/{posting_id}", response_model=PublicPostingOut)
def open_posting(posting_id: str, db: DbSession):
    return service.get_open_posting(db, posting_id)


@public_router.post(
    "/postings/{posting_id}/applications", response_model=PublicApplicationOut, status_code=201
)
def apply(
    posting_id: str,
    db: DbSession,
    full_name: Annotated[str, Form()],
    email: Annotated[str, Form()],
    consent: Annotated[bool, Form()],
    cv: Annotated[UploadFile, File()],
    phone: Annotated[str | None, Form()] = None,
    city: Annotated[str | None, Form()] = None,
    cover_message: Annotated[str | None, Form()] = None,
    documents: Annotated[list[UploadFile] | None, File()] = None,
    document_types: Annotated[list[DocType] | None, Form()] = None,
):
    """multipart/form-data. `cv` is required; other files go in `documents`, each with its type
    at the same position in `document_types`. `consent` (processing of the data for this
    recruitment) must be true."""
    if not consent:
        raise AppError(
            422, "validation_error", "Invalid request", [{"path": "consent", "code": "required"}]
        )
    documents = documents or []
    document_types = document_types or []
    if len(documents) != len(document_types) or len(documents) + 1 > MAX_FILES:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "document_types", "code": "one_type_per_document", "max_files": MAX_FILES}],
        )
    if "cv" in document_types:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": "document_types", "code": "cv_goes_in_cv_field"}],
        )
    try:
        data = ApplicationCreate(
            full_name=full_name, email=email, phone=phone, city=city, cover_message=cover_message
        )
    except ValidationError as exc:
        raise AppError(
            422,
            "validation_error",
            "Invalid request",
            [{"path": ".".join(map(str, e["loc"])), "code": e["type"]} for e in exc.errors()],
        ) from None
    files = [("cv", cv.filename, _read(cv))]
    files += [(t, f.filename, _read(f)) for t, f in zip(document_types, documents, strict=True)]
    return service.public_apply(
        db,
        posting_id,
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        city=data.city,
        cover_message=data.cover_message,
        files=files,
    )
