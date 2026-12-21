from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import FileResponse, JSONResponse

from app.dependencies.db import DbSession
from app.dependencies.service_key import ServiceKey, require_service_key
from app.modules.gestion_candidatures import cv_import
from app.services import audit, storage

router = APIRouter(
    prefix="/api/internal",
    tags=["internal"],
    dependencies=[Depends(require_service_key)],
)


@router.post("/candidates/import")
def import_candidate(service: ServiceKey, db: DbSession, payload: Annotated[dict, Body()]):
    """201 imported, 200 unchanged, 404 unknown association, 409 digest or extraction
    conflict, 422 invalid payload (paths and codes only)."""
    status, receipt = cv_import.import_profile(db, payload, service)
    return JSONResponse(receipt, status_code=status)


@router.get("/documents")
def documents_by_digest(
    db: DbSession, sha256: Annotated[str, Query(min_length=64, max_length=64)]
) -> list[dict]:
    return cv_import.documents_by_digest(db, sha256)


@router.get("/documents/{document_id}/content")
def document_content(document_id: str, service: ServiceKey, db: DbSession):
    doc = cv_import.document_for_service(db, document_id)
    audit.record(
        db,
        actor_id=None,
        action="document_read_by_service",
        entity_type="document",
        entity_id=doc.public_id,
        after={"service": service},
    )
    return FileResponse(
        storage.path_for(doc.storage_key),
        media_type=doc.content_type or "application/octet-stream",
        headers={"Cache-Control": "no-store"},
    )
