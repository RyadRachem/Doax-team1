"""The shared (Redis) rate-limit store, with a fake client that runs the script's logic."""

from app.middleware.rate_limit import _LUA, RedisWindowStore


class FakeRedis:
    def __init__(self) -> None:
        self.zsets: dict[str, dict[str, int]] = {}
        self.calls = []

    def register_script(self, source):
        assert source == _LUA

        def run(keys, args):
            self.calls.append((keys, args))
            key, (now, window, limit, member) = keys[0], args
            z = {m: s for m, s in self.zsets.get(key, {}).items() if s > now - window}
            self.zsets[key] = z
            if len(z) >= limit:
                return max(1, min(z.values()) + window - now)
            z[member] = now
            return 0

        return run


class DownRedis:
    def register_script(self, source):
        def run(keys, args):
            raise ConnectionError("refused")

        return run


def test_redis_store_limits_across_calls():
    fake = FakeRedis()
    store = RedisWindowStore(fake)
    assert [store.hit("login:ip:1.2.3.4", 2, 60) for _ in range(3)] == [0, 0, 60]
    assert fake.calls[0][0] == ["doxa:rl:login:ip:1.2.3.4"]
    assert fake.calls[0][1][1] == 60_000  # window in milliseconds
    # another key has its own window
    assert store.hit("login:ip:5.6.7.8", 2, 60) == 0


def test_redis_down_lets_requests_through():
    assert RedisWindowStore(DownRedis()).hit("public:ip:x", 1, 60) == 0
