"""Authentication / authorisation dependencies and a simple rate limiter."""
from __future__ import annotations

import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User, UserRole

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AppError(401, "unauthorized", "Missing bearer token")
    payload = decode_access_token(creds.credentials)
    if not payload:
        raise AppError(401, "unauthorized", "Invalid or expired token")
    try:
        user = db.get(User, uuid.UUID(payload["sub"]))
    except (ValueError, KeyError):
        user = None
    if user is None or not user.is_active:
        raise AppError(401, "unauthorized", "User not found or inactive")
    return user


def require_role(*roles: UserRole):
    allowed = {r.value for r in roles}

    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise AppError(403, "forbidden", f"Requires role: {', '.join(sorted(allowed))}")
        return user

    return _dep


require_reviewer = require_role(UserRole.ADMIN, UserRole.REVIEWER)
require_admin = require_role(UserRole.ADMIN)


class RateLimiter:
    """Sliding-window limiter per client key. In-memory: per API instance.

    With several API replicas, put a shared limiter (Redis / gateway) in front;
    this is documented as a limitation.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                retry = int(window - (now - q[0])) + 1
                raise AppError(429, "rate_limited", f"Too many requests; retry in {retry}s", {"retry_after": retry})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def upload_rate_limit(request: Request) -> None:
    limiter.check(f"upload:{client_key(request)}", get_settings().upload_rate_limit_per_minute)


def auth_rate_limit(request: Request) -> None:
    limiter.check(f"auth:{client_key(request)}", 20)
