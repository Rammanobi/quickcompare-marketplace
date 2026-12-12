"""In-memory politeness: a token bucket per platform and a circuit breaker.

One-day build, single process, so no Redis. Clock and sleep are injectable so tests never wait.
"""

import time
from collections.abc import Callable

from app.comparator import policy

BLOCK_COOLDOWN_SECONDS = 30 * 60


class TokenBucket:
    def __init__(self, rate_per_second: float, capacity: float = 1.0,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.rate, self.capacity = rate_per_second, capacity
        self._clock, self._sleep = clock, sleep
        self._tokens = capacity
        self._last = clock()

    def acquire(self) -> None:
        """Block until one token is available."""
        while True:
            now = self._clock()
            self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
            self._last = now
            if self._tokens >= 1:
                self._tokens -= 1
                return
            self._sleep((1 - self._tokens) / self.rate)


class RateLimiter:
    """One bucket per platform, rate taken from policy (default 1 request / 2 s)."""

    def __init__(self, enabled: bool = True, rate_per_second: float | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.enabled, self._rate = enabled, rate_per_second
        self._clock, self._sleep = clock, sleep
        self._buckets: dict[str, TokenBucket] = {}

    def acquire(self, platform: str) -> None:
        if not self.enabled:
            return
        bucket = self._buckets.get(platform)
        if bucket is None:
            rate = self._rate
            if rate is None:
                default = {"requests": 1, "per_seconds": 2}
                r = (policy.policy_for(platform) or {}).get("rate", default)
                rate = r["requests"] / r["per_seconds"]
            bucket = self._buckets[platform] = TokenBucket(rate, 1.0, self._clock, self._sleep)
        bucket.acquire()


class CircuitBreaker:
    """Opens for 30 minutes after a Blocked. While open, the platform is skipped."""

    def __init__(self, cooldown_seconds: float = BLOCK_COOLDOWN_SECONDS,
                 clock: Callable[[], float] = time.time):
        self.cooldown, self._clock = cooldown_seconds, clock
        self._open_until: dict[str, float] = {}

    def open(self, platform: str) -> None:
        self._open_until[platform] = self._clock() + self.cooldown

    def is_open(self, platform: str) -> bool:
        until = self._open_until.get(platform)
        if until is None:
            return False
        if self._clock() >= until:
            del self._open_until[platform]
            return False
        return True

    def reset(self, platform: str | None = None) -> None:
        if platform is None:
            self._open_until.clear()
        else:
            self._open_until.pop(platform, None)


rate_limiter = RateLimiter()
circuit_breaker = CircuitBreaker()
