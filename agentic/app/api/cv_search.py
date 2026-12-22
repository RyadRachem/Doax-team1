"""CV evidence search, live: indexing status and refresh for one recruitment.

The search itself is Fadoua's guarded evidence API (app/rag/guarded.py), mounted under /evidence by
app.main when CV_SEARCH_ROOT is configured. Both read the scope from the backend for every call.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.roles.backend import BackendError

router = APIRouter(prefix="/cv-search", tags=["CV search"])
bearer = HTTPBearer(auto_error=False)
RequestRef = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
STATUS = {"unauthenticated": 401, "forbidden": 403, "not_found": 404, "rate_limited": 429}


def _call(request: Request, auth: HTTPAuthorizationCredentials | None, work):
    index = getattr(request.app.state, "cv_index", None)
    if index is None:
        return JSONResponse(status_code=503, content={"error": "cv_search_disabled"})
    if not auth:
        return JSONResponse(status_code=401, content={"error": "unauthenticated"})
    try:
        return work(index, auth.credentials)
    except BackendError as exc:
        return JSONResponse(status_code=STATUS.get(exc.code, 503), content={"error": exc.code})


@router.get("/{request_id}")
def status(request_id: RequestRef, request: Request, auth=Depends(bearer)):
    """Tools allowed now, the job skills the search recognizes, and each authorized CV's processing state."""
    return _call(request, auth, lambda index, token: index.status(token, request_id))


@router.post("/{request_id}/sync")
def sync(request_id: RequestRef, request: Request, auth=Depends(bearer)):
    """Index new or changed CVs of the authorized applications (recruiter, screening or shortlist stage)."""
    return _call(request, auth, lambda index, token: index.sync(token, request_id))
