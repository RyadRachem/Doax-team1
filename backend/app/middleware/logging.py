import json
import logging
import re
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.context import request_id_var

logger = logging.getLogger("doxa.access")

_LINK_TOKEN = re.compile(r"(/public/candidate/)[^/?#]+")


def mask_path(path: str) -> str:
    """Link tokens are credentials: they never reach the logs."""
    return _LINK_TOKEN.sub(r"\1***", path)


class AccessLogMiddleware:
    """Logs method, masked path, user, status and duration. No query string, no body, no headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status = {"code": 500}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            state = scope.get("state", {})
            logger.info(
                json.dumps(
                    {
                        "request_id": request_id_var.get(),
                        "method": scope["method"],
                        "path": mask_path(scope["path"]),
                        "user": state.get("user_id"),
                        "status": status["code"],
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    }
                )
            )
