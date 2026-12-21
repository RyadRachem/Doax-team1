import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError
from app.middleware.responses import error_payload

logger = logging.getLogger("doxa.errors")

_HTTP_CODES = {
    404: "not_found",
    405: "method_not_allowed",
    401: "not_authenticated",
    403: "forbidden",
    413: "payload_too_large",
    415: "unsupported_media_type",
}


def _json(status: int, code: str, message: str, details=None, headers=None) -> JSONResponse:
    return JSONResponse(error_payload(code, message, details), status_code=status, headers=headers)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return _json(exc.status_code, exc.code, exc.message, exc.details, exc.headers)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _HTTP_CODES.get(exc.status_code, "http_error")
    message = {404: "Not found", 405: "Method not allowed"}.get(exc.status_code, "Request failed")
    return _json(exc.status_code, code, message, headers=getattr(exc, "headers", None))


async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Field paths and error codes only: submitted values never echo back (may be personal data).
    details = [
        {"path": ".".join(str(p) for p in err["loc"]), "code": err["type"]} for err in exc.errors()
    ]
    return _json(422, "validation_error", "Invalid request", details)


async def integrity_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("integrity error request_id=%s", request.state.request_id)
    return _json(409, "integrity_error", "The request conflicts with existing data")


async def operational_handler(request: Request, exc: OperationalError) -> JSONResponse:
    logger.error("database unavailable request_id=%s", request.state.request_id)
    return _json(503, "database_unavailable", "Service temporarily unavailable")


def install_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(IntegrityError, integrity_handler)
    app.add_exception_handler(OperationalError, operational_handler)
