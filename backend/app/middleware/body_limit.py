import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.middleware.responses import send_json_error

_UPLOAD_PATHS = (
    re.compile(r"^/applications/[^/]+/documents$"),
    re.compile(r"^/public/candidate/[^/]+/documents$"),
    re.compile(r"^/public/postings/[^/]+/applications$"),
)


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Rejects bodies above the limit with 413, by Content-Length and while streaming."""

    def __init__(self, app: ASGIApp, default: int, upload: int, internal: int) -> None:
        self.app = app
        self.default = default
        self.upload = upload
        self.internal = internal

    def limit_for(self, path: str) -> int:
        if path.startswith("/api/internal/"):
            return self.internal
        if any(p.match(path) for p in _UPLOAD_PATHS):
            return self.upload
        return self.default

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await send_json_error(send, 413, "payload_too_large", "Request body too large")
            return

        received = 0
        state = {"started": False, "rejected": False}

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit and not state["rejected"]:
                    # The framework may swallow an exception raised while it reads the body (and
                    # turn it into a 400), so the 413 is sent here and the app's output is dropped.
                    state["rejected"] = True
                    if not state["started"]:
                        state["started"] = True
                        await send_json_error(
                            send, 413, "payload_too_large", "Request body too large"
                        )
                    raise _TooLarge
            return message

        async def tracked_send(message: Message) -> None:
            if state["rejected"]:
                return
            if message["type"] == "http.response.start":
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracked_send)
        except _TooLarge:
            pass
