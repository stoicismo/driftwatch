from __future__ import annotations

import threading
import time
from collections.abc import Callable


class PerHostRateLimiter:
    """Spaces requests to each host by at least a minimum interval.

    Slots are reserved under a lock and slept for outside it, so concurrent
    workers queue up politely instead of stampeding the same host. Both the
    clock and the sleeper are injectable for deterministic tests.
    """

    def __init__(
        self,
        min_interval_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._default_interval = min_interval_seconds
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_allowed: dict[str, float] = {}

    def wait(self, host: str, min_interval_seconds: float | None = None) -> None:
        interval = (
            self._default_interval
            if min_interval_seconds is None
            else max(min_interval_seconds, self._default_interval)
        )
        if interval <= 0:
            return
        with self._lock:
            now = self._clock()
            allowed_at = max(now, self._next_allowed.get(host, now))
            delay = allowed_at - now
            self._next_allowed[host] = allowed_at + interval
        if delay > 0:
            self._sleep(delay)
