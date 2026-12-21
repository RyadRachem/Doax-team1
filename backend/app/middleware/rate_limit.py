import threading
import time
from collections import defaultdict, deque

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings, parse_rate
from app.middleware.responses import send_json_error


class SlidingWindowStore:
    """In-process sliding window. One store per process: with N workers the effective limit is
    N times higher. Chosen because the stack has no Redis and tests stay deterministic."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: int) -> int:
        """Records a hit. Returns 0 if allowed, else seconds to wait."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(1, int(window - (now - q[0])) + 1)
            q.append(now)
            return 0

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


store = SlidingWindowStore()


def check_limit(key: str, rule: str) -> int:
    limit, window = parse_rate(rule)
    return store.hit(key, limit, window)


class RateLimitMiddleware:
    """Per-IP limits on login, public and internal routes. The per-email login limit lives in the
    login service because the email is in the body."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def rule_for(self, path: str, method: str) -> tuple[str, str] | None:
        s = get_settings()
        if path == "/auth/login" and method == "POST":
            return "login", s.rate_login_ip
        if path.startswith("/public/"):
            return "public", s.rate_public_ip
        if path.startswith("/api/internal/"):
            return "internal", s.rate_internal_ip
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rule = self.rule_for(scope["path"], scope["method"])
        if rule:
            client = scope.get("client") or ("unknown", 0)
            wait = check_limit(f"{rule[0]}:ip:{client[0]}", rule[1])
            if wait:
                await send_json_error(
                    send,
                    429,
                    "rate_limited",
                    "Too many requests",
                    headers={"Retry-After": str(wait)},
                )
                return
        await self.app(scope, receive, send)
