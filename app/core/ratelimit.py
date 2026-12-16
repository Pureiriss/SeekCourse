from __future__ import annotations

import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from .errors import AppError


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check(self, key: str) -> float | None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window_seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(0.0, self.window_seconds - (now - hits[0]))
            hits.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class ConcurrencyLimiter:
    def __init__(self, per_account_limit: int = 1, global_limit: int = 2):
        self.per_account_limit = per_account_limit
        self.global_limit = global_limit
        self._global_active = 0
        self._per_account: dict[int, int] = {}
        self._lock = Lock()

    @contextmanager
    def acquire(self, account_id: int) -> Iterator[None]:
        with self._lock:
            account_active = self._per_account.get(account_id, 0)
            if (
                self._global_active >= self.global_limit
                or account_active >= self.per_account_limit
            ):
                raise AppError(
                    429,
                    "RATE_LIMITED",
                    "并发请求过多，请稍后再试。",
                    headers={"Retry-After": "1"},
                )
            self._global_active += 1
            self._per_account[account_id] = account_active + 1
        try:
            yield
        finally:
            with self._lock:
                self._global_active = max(0, self._global_active - 1)
                remaining = self._per_account.get(account_id, 0) - 1
                if remaining <= 0:
                    self._per_account.pop(account_id, None)
                else:
                    self._per_account[account_id] = remaining

    def reset(self) -> None:
        with self._lock:
            self._global_active = 0
            self._per_account.clear()


login_limiter = SlidingWindowLimiter(limit=10, window_seconds=60)
upload_concurrency_limiter = ConcurrencyLimiter(per_account_limit=1, global_limit=2)
qa_concurrency_limiter = ConcurrencyLimiter(per_account_limit=1, global_limit=2)
