"""Per-user token buckets for /api/ask (M3, security audit 2026-10-30): one turn can start ~4 `claude -p` children, so an
unthrottled user can exhaust the machine and the LLM budget. In-process (one worker): a restart refills the buckets.

TRACE: ADR-0038; security audit M3
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections.abc import Callable


class TokenBucket:
    def __init__(self, capacity: int, per_seconds: float, clock: Callable[[], float] = time.monotonic):
        self.capacity, self.rate, self._clock = float(capacity), capacity / per_seconds, clock
        self.tokens, self.t = float(capacity), clock()

    def take(self) -> float:
        """0.0 when a token was taken, else the seconds until one is available."""
        now = self._clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.t) * self.rate)
        self.t = now
        if self.tokens >= 1:
            self.tokens -= 1
            return 0.0
        return (1 - self.tokens) / self.rate


class AskLimiter:
    """A minute bucket and a day bucket per user; a turn must fit in both."""

    def __init__(self, per_min: int | None = None, per_day: int | None = None, clock=time.monotonic):
        self.per_min = (
            per_min if per_min is not None else int(os.environ.get("SPP_CONSULTA_RATE_PER_MIN", "10"))
        )
        self.per_day = (
            per_day if per_day is not None else int(os.environ.get("SPP_CONSULTA_RATE_PER_DAY", "300"))
        )
        self._clock, self._lock = clock, threading.Lock()
        self._b: dict[str, tuple[TokenBucket, TokenBucket]] = {}

    def check(self, user: str) -> tuple[float, str] | None:
        """None = allowed. Otherwise (retry_after_s, which window)."""
        with self._lock:
            if user not in self._b:
                self._b[user] = (
                    TokenBucket(self.per_min, 60, self._clock),
                    TokenBucket(self.per_day, 86400, self._clock),
                )
            minute, day = self._b[user]
            wait_m = minute.take()
            if wait_m:
                return wait_m, "minuto"
            wait_d = day.take()
            if wait_d:
                minute.tokens += 1  # the turn did not run: give the minute token back
                return wait_d, "día"
        return None


def too_many_message(window: str, retry_after: float) -> str:
    secs = max(1, math.ceil(retry_after))
    when = f"{secs} s" if secs < 120 else f"{math.ceil(secs / 60)} min"
    return (
        f"Has alcanzado el límite de consultas por {window}. Espera {when} y vuelve a intentarlo; "
        "si necesitas más cuota, díselo al equipo de SPP Monitor."
    )


ask_limiter = AskLimiter()
