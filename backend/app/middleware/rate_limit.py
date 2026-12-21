import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from functools import lru_cache

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings, parse_rate
from app.middleware.responses import send_json_error

logger = logging.getLogger("doxa.rate_limit")


class SlidingWindowStore:
    """In-process sliding window. One store per process: with N workers the effective limit is
    N times higher. Used when RATE_LIMIT_REDIS_URL is empty (single worker, tests)."""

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


# Atomic sliding window on a sorted set: drop expired hits, refuse when full (returning the
# milliseconds until the oldest hit expires), else record this hit.
_LUA = """
local key, now, window, limit, member = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]),
    tonumber(ARGV[3]), ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
if redis.call('ZCARD', key) >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  return math.max(1, tonumber(oldest[2]) + window - now)
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return 0
"""


class RedisWindowStore:
    """Sliding window shared by every worker (RATE_LIMIT_REDIS_URL). If Redis cannot be reached
    the request is allowed and a warning is logged: the limiter never takes the API down."""

    def __init__(self, client) -> None:
        self._client = client
        self._script = client.register_script(_LUA)

    def hit(self, key: str, limit: int, window: int) -> int:
        now_ms = int(time.time() * 1000)
        try:
            wait_ms = int(
                self._script(
                    keys=[f"doxa:rl:{key}"],
                    args=[now_ms, window * 1000, limit, f"{now_ms}-{uuid.uuid4().hex}"],
                )
            )
        except Exception as exc:  # connection refused, timeout, ...
            logger.warning("rate limit store unavailable: %s", type(exc).__name__)
            return 0
        return 0 if wait_ms <= 0 else max(1, (wait_ms + 999) // 1000)

    def clear(self) -> None:
        for k in self._client.scan_iter("doxa:rl:*"):
            self._client.delete(k)


store = SlidingWindowStore()


@lru_cache
def _redis_store(url: str) -> RedisWindowStore:
    import redis

    return RedisWindowStore(
        redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
    )


def current_store() -> SlidingWindowStore | RedisWindowStore:
    url = get_settings().rate_limit_redis_url
    return _redis_store(url) if url else store


def check_limit(key: str, rule: str) -> int:
    limit, window = parse_rate(rule)
    return current_store().hit(key, limit, window)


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
