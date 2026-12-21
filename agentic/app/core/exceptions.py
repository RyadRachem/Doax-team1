from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AgentError(Exception):
    """Base error. `code` is stable and meant for the frontend."""

    status_code = 400
    code = "agent_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(AgentError):
    status_code = 404
    code = "not_found"


class PermissionDeniedError(AgentError):
    status_code = 403
    code = "permission_denied"


class AuthenticationError(AgentError):
    status_code = 401
    code = "unauthenticated"


class InvalidStateError(AgentError):
    status_code = 409
    code = "invalid_state"


class StaleDataError(AgentError):
    """The data changed since the proposal was made: it must be prepared again."""

    status_code = 409
    code = "stale_data"


class LLMUnavailableError(AgentError):
    status_code = 503
    code = "llm_unavailable"


class BackendUnavailableError(AgentError):
    status_code = 502
    code = "backend_unavailable"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AgentError)
    async def _handle(_: Request, exc: AgentError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )
