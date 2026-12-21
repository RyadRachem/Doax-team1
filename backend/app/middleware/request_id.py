import re
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.context import ai_assisted_var, operation_key_var, request_id_var

_SAFE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_KEY = re.compile(r"^[A-Za-z0-9._:-]{1,100}$")


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        incoming = headers.get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _SAFE.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(rid)
        ai = headers.get(b"x-ai-assisted", b"").decode("latin-1").strip().lower()
        ai_token = ai_assisted_var.set(ai in ("true", "1", "yes"))
        key = headers.get(b"idempotency-key", b"").decode("latin-1").strip()
        key_token = operation_key_var.set(key if _KEY.match(key) else None)
        scope.setdefault("state", {})["request_id"] = rid

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = rid
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)
            ai_assisted_var.reset(ai_token)
            operation_key_var.reset(key_token)
