import logging

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.context import request_id_var
from app.middleware.responses import send_json_error

logger = logging.getLogger("doxa.errors")


class CatchAllErrorMiddleware:
    """Turns any unexpected exception into the standard 500 body. Never leaks the exception text."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = {"value": False}

        async def tracked_send(message):
            if message["type"] == "http.response.start":
                started["value"] = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as exc:
            # exc_info is logged for operators; it can hold SQL but never goes to the client.
            logger.error(
                "unhandled error request_id=%s type=%s",
                request_id_var.get(),
                type(exc).__name__,
                exc_info=True,
            )
            if started["value"]:
                raise
            await send_json_error(send, 500, "internal_error", "Unexpected error")
