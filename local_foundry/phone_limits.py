"""Bounded, volatile source counters; addresses never leave this object."""

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock

RATE_PER_SECOND = 60
RATE_BURST = 120
FAILURE_THRESHOLD = 5
MAX_LOCKOUT_SECONDS = 300
MAX_SOURCES = 1024
SOURCE_IDLE_SECONDS = 600
MAX_CONNECTIONS = 8
MAX_UNAUTHENTICATED = 4


class ConnectionBudget:
    """One budget shared by old/new listeners during a Wi-Fi rebind."""

    def __init__(self) -> None:
        self.total = BoundedSemaphore(MAX_CONNECTIONS)
        self.unauthenticated = BoundedSemaphore(MAX_UNAUTHENTICATED)
        self.authentication = Lock()


@dataclass
class _Source:
    updated: float
    tokens: float = RATE_BURST
    connection_tokens: float = RATE_BURST
    failures: int = 0
    blocked_until: float = 0


class SourceLimits:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._sources: dict[str, _Source] = {}
        self._lock = Lock()

    def check(self, source: str, *, transport: bool = False) -> tuple[int, str]:
        """Charge one HTTP request, returning a bounded cooldown and fixed event."""
        now = self.clock()
        with self._lock:
            self._expire(now)
            state = self._sources.get(source)
            if state is None:
                if len(self._sources) >= MAX_SOURCES:
                    return MAX_LOCKOUT_SECONDS, "source_capacity"
                state = self._sources[source] = _Source(now)
            elapsed = max(0.0, now - state.updated)
            state.tokens = min(RATE_BURST, state.tokens + elapsed * RATE_PER_SECOND)
            state.connection_tokens = min(RATE_BURST, state.connection_tokens + elapsed * RATE_PER_SECOND)
            state.updated = now
            if transport:
                if state.connection_tokens < 1:
                    return 1, "rate_limited"
                state.connection_tokens -= 1
                return 0, ""
            if state.blocked_until > now:
                return min(MAX_LOCKOUT_SECONDS, math.ceil(state.blocked_until - now)), "auth_locked"
            if state.tokens < 1:
                return 1, "rate_limited"
            state.tokens -= 1
            return 0, ""

    def failed(self, source: str) -> int:
        with self._lock:
            state = self._sources[source]
            state.failures = min(state.failures + 1, FAILURE_THRESHOLD + MAX_LOCKOUT_SECONDS.bit_length())
            if state.failures >= FAILURE_THRESHOLD:
                delay = min(MAX_LOCKOUT_SECONDS, 2 ** (state.failures - FAILURE_THRESHOLD))
                state.blocked_until = self.clock() + delay
            return state.failures

    def succeeded(self, source: str) -> None:
        with self._lock:
            state = self._sources[source]
            state.failures = 0
            state.blocked_until = 0

    def _expire(self, now: float) -> None:
        expired = [ip for ip, state in self._sources.items() if now - state.updated >= SOURCE_IDLE_SECONDS]
        for ip in expired:
            del self._sources[ip]
