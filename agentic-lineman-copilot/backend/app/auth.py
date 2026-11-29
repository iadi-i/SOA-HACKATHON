"""Reviewer auth: a shared PIN sent in the X-Reviewer-PIN header.

Because the site is public, wrong PINs are rate-limited per client IP:
after MAX_FAILURES wrong attempts within WINDOW seconds that IP is locked out
for WINDOW seconds. Use a long REVIEWER_PIN (8+ characters) when deployed.
"""
import hmac
import threading
import time

from fastapi import Header, HTTPException, Request

from .config import REVIEW_PIN_REQUIRED, REVIEWER_PIN

MAX_FAILURES = 5
WINDOW = 300  # seconds

_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


def client_ip(request: Request) -> str:
    # Render / Railway / most hosts put the real client first in X-Forwarded-For.
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def _check_locked(ip: str) -> None:
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(ip, []) if now - t < WINDOW]
        _failures[ip] = recent
        if len(recent) >= MAX_FAILURES:
            raise HTTPException(429, "Too many wrong PINs. Try again in a few minutes.")


def _record_failure(ip: str) -> None:
    with _lock:
        _failures.setdefault(ip, []).append(time.time())


def verify(pin: str | None, request: Request) -> bool:
    ip = client_ip(request)
    _check_locked(ip)
    ok = bool(pin) and hmac.compare_digest(pin.encode(), REVIEWER_PIN.encode())
    if not ok:
        _record_failure(ip)
    return ok


def require_reviewer(request: Request, x_reviewer_pin: str | None = Header(default=None)) -> None:
    if not REVIEW_PIN_REQUIRED:  # review is open by default (see config.REVIEW_PIN_REQUIRED)
        return
    if not verify(x_reviewer_pin, request):
        raise HTTPException(status_code=401, detail="Invalid or missing reviewer PIN")
