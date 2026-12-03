"""Rate limiting and admin authentication."""
from __future__ import annotations

import hmac
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request

from app.core.config import get_settings


class RateLimiter:
    """In-memory sliding-window limiter keyed by client IP. Suitable for a single
    process; put a shared limiter (e.g. at the reverse proxy / Redis) in front
    when running multiple workers."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_minute:
                return False, int(60 - (now - q[0])) + 1
            q.append(now)
            if len(self._hits) > 10000:  # bound memory
                for k in [k for k, v in self._hits.items() if not v][:5000]:
                    del self._hits[k]
            return True, 0


_limiter: RateLimiter | None = None


def get_limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = RateLimiter(get_settings().rate_limit_per_minute)
    return _limiter


def client_ip(request: Request) -> str:
    """Client IP for rate limiting. X-Forwarded-For is honoured only when the
    direct peer is a trusted proxy (e.g. the Next.js server), so clients cannot
    spoof it to evade limits."""
    peer = request.client.host if request.client else "unknown"
    if peer in get_settings().trusted_proxy_set:
        xff = request.headers.get("x-forwarded-for", "")
        first = xff.split(",")[0].strip()
        if first:
            return first
    return peer


async def rate_limit(request: Request) -> None:
    ok, retry = get_limiter().check(client_ip(request))
    if not ok:
        raise HTTPException(status_code=429, detail=f"Too many requests. Retry in {retry}s.",
                            headers={"Retry-After": str(retry)})


async def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    expected = get_settings().admin_api_key
    if not expected:
        raise HTTPException(status_code=403, detail="Admin endpoints are disabled (ADMIN_API_KEY not set).")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Admin-Token.")
