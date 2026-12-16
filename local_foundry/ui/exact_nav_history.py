"""Bounded back/forward history for successful native navigation."""

from __future__ import annotations

from typing import Any

Route = tuple[Any, ...]


class ExactNavHistory:
    """Track routes without performing navigation or retaining any UI objects."""

    def __init__(self, limit: int = 50) -> None:
        if limit < 1:
            raise ValueError("Navigation history must retain at least one route")
        self._limit = limit
        self._routes: list[Route] = []
        self._index = -1

    @property
    def current(self) -> Route | None:
        return self._routes[self._index] if self._index >= 0 else None

    @property
    def can_back(self) -> bool:
        return self.peek(-1) is not None

    @property
    def can_forward(self) -> bool:
        return self.peek(1) is not None

    def record(self, key: Route) -> bool:
        """Record a successful new route. Adjacent duplicates leave the stack alone."""
        if not isinstance(key, tuple):
            raise TypeError("Navigation route must be a tuple")
        if key == self.current:
            return False
        del self._routes[self._index + 1 :]
        self._routes.append(key)
        if len(self._routes) > self._limit:
            del self._routes[: len(self._routes) - self._limit]
        self._index = len(self._routes) - 1
        return True

    def peek(self, delta: int) -> Route | None:
        """Return the adjacent destination without moving the history cursor."""
        if delta not in (-1, 1) or self._index < 0:
            return None
        index = self._index + delta
        return self._routes[index] if 0 <= index < len(self._routes) else None

    def commit(self, delta: int) -> Route | None:
        """Advance the cursor only after the caller successfully visits peek(delta)."""
        target = self.peek(delta)
        if target is not None:
            self._index += delta
        return target
