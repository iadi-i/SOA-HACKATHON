"""Admin-only login, sessions and authorization.

Who is an admin is decided only by the server-side `portal_users` table (role = 'admin',
active = 1). Accounts and roles are created with scripts/create_admin.py or SQL; there is no
sign-up, and no API that changes a role. Nothing the browser sends (cookies aside) and no
user-editable metadata (e.g. Supabase user_metadata) is ever used to decide access.

Passwords
  * ADMIN_AUTH_PROVIDER=supabase (default when SUPABASE_URL + SUPABASE_SERVICE_KEY are set):
    checked by Supabase Auth, which stores the bcrypt hash. The backend calls Supabase with the
    service key; the browser never talks to Supabase and never gets a Supabase token.
  * ADMIN_AUTH_PROVIDER=local: scrypt hash in portal_users.password_hash (local development).

Sessions
  * A random 256-bit token in an HttpOnly, SameSite=Strict cookie (Secure on HTTPS).
    Only its SHA-256 is stored (admin_sessions), so a database leak does not leak sessions.
  * Expires after ADMIN_SESSION_HOURS, or ADMIN_IDLE_MINUTES without activity; logout deletes it.
  * Every admin request re-reads the user's role from the database, so removing an admin
    (or deactivating them) takes effect on their very next request.

Brute force
  * Failed logins are limited per client IP and per email (sliding window); over the limit the
    API answers 429 with Retry-After, before any password is checked.

CSRF
  * SameSite=Strict cookie, plus every state-changing admin request must come from this site's
    own origin (Origin / Referer header).
"""
import base64
import hashlib
import hmac
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests
from fastapi import HTTPException, Request, Response

from . import database as db
from .config import (ADMIN_ALLOWED_ORIGINS, ADMIN_AUTH_PROVIDER, ADMIN_IDLE_MINUTES, ADMIN_SESSION_HOURS,
                     APP_ENV, SUPABASE_SERVICE_KEY, SUPABASE_URL)
from .auth import client_ip

log = logging.getLogger("admin_auth")

COOKIE = "br_admin_session"
MAX_EMAIL_FAILURES = 5          # per email address ...
MAX_IP_FAILURES = 10            # ... and per client IP ...
FAIL_WINDOW = 15 * 60           # ... within 15 minutes
TOUCH_EVERY = 60                # seconds between last_seen_at writes
MIN_PASSWORD_LEN = 12
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class AuthUnavailable(Exception):
    """The password provider could not be reached (not the user's fault)."""


# ------------------------------------------------------------------ helpers
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()[:254]


def audit(event: str, request: Request | None = None, email: str | None = None, detail: str = "") -> None:
    try:
        db.execute("INSERT INTO admin_audit_log (email, event, ip, detail, created_at) VALUES (?,?,?,?,?)",
                   (email, event, client_ip(request) if request else None, detail[:300], db.now_iso()))
    except Exception:   # auditing must never break a login
        log.exception("Could not write admin audit entry")


# ------------------------------------------------------------------ passwords (local provider)
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, dklen=64, **_SCRYPT)
    return "scrypt${n}${r}${p}$".format(**_SCRYPT) + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(password: str, stored: str | None) -> bool:
    try:
        algo, n, r, p, salt, dk = (stored or _DUMMY_HASH).split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=64, n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(got, base64.b64decode(dk)) and stored is not None
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))   # same work for unknown emails (no timing leak)


# ------------------------------------------------------------------ passwords (Supabase Auth)
def supabase_headers() -> dict:
    h = {"apikey": SUPABASE_SERVICE_KEY, "Content-Type": "application/json"}
    if SUPABASE_SERVICE_KEY.startswith("eyJ"):        # legacy JWT service_role key
        h["Authorization"] = f"Bearer {SUPABASE_SERVICE_KEY}"
    return h


def _supabase_check(email: str, password: str) -> str | None:
    """Return the Supabase auth user id if the password is right, None if it is wrong."""
    try:
        r = requests.post(f"{SUPABASE_URL}/auth/v1/token?grant_type=password", headers=supabase_headers(),
                          json={"email": email, "password": password}, timeout=10)
    except requests.RequestException as e:
        raise AuthUnavailable(type(e).__name__) from e
    if r.status_code == 200:
        data = r.json()
        user_id = (data.get("user") or {}).get("id")
        token = data.get("access_token")
        if token:   # we only needed the check; end the Supabase session right away
            try:
                requests.post(f"{SUPABASE_URL}/auth/v1/logout", timeout=5,
                              headers={"apikey": SUPABASE_SERVICE_KEY, "Authorization": f"Bearer {token}"})
            except requests.RequestException:
                pass
        return user_id
    if r.status_code in (400, 401, 403, 422):
        return None
    raise AuthUnavailable(f"Supabase Auth answered {r.status_code}")


def check_credentials(email: str, password: str) -> dict | None:
    """The portal_users row for these credentials (any role), or None if they are wrong / unknown."""
    if ADMIN_AUTH_PROVIDER == "supabase":
        auth_id = _supabase_check(email, password)
        if not auth_id:
            return None
        return db.query_one("SELECT * FROM portal_users WHERE auth_user_id = ?", (auth_id,)) or {"_unregistered": True}
    user = db.query_one("SELECT * FROM portal_users WHERE email = ?", (email,))
    ok = verify_password(password, user["password_hash"] if user else None)
    return user if ok else None


# ------------------------------------------------------------------ rate limiting
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()


def _recent(key: str) -> list[float]:
    now = time.time()
    lst = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW]
    if lst:
        _fails[key] = lst
    else:
        _fails.pop(key, None)
    return lst


def check_rate_limit(ip: str, email: str) -> None:
    with _lock:
        for key, limit in ((f"ip:{ip}", MAX_IP_FAILURES), (f"email:{email}", MAX_EMAIL_FAILURES)):
            lst = _recent(key)
            if len(lst) >= limit:
                wait = int(FAIL_WINDOW - (time.time() - lst[0])) + 1
                raise HTTPException(429, f"Too many failed attempts. Try again in {max(1, wait // 60)} minute(s).",
                                    headers={"Retry-After": str(wait)})


def record_failure(ip: str, email: str) -> None:
    with _lock:
        now = time.time()
        _fails.setdefault(f"ip:{ip}", []).append(now)
        _fails.setdefault(f"email:{email}", []).append(now)


def clear_failures(email: str) -> None:
    with _lock:
        _fails.pop(f"email:{email}", None)


# ------------------------------------------------------------------ origin check (CSRF)
def same_origin(request: Request) -> bool:
    src = request.headers.get("origin") or request.headers.get("referer")
    if not src:
        return False
    parts = urlsplit(src)
    origin = f"{parts.scheme}://{parts.netloc}"
    host = request.headers.get("host") or ""
    return parts.netloc == host or origin in ADMIN_ALLOWED_ORIGINS


# ------------------------------------------------------------------ sessions
def _is_https(request: Request) -> bool:
    return APP_ENV == "production" or request.headers.get("x-forwarded-proto") == "https" or request.url.scheme == "https"


def create_session(response: Response, request: Request, user: dict) -> None:
    # A new token for every login (no session fixation); any session this browser had is dropped.
    end_session(request)
    token = secrets.token_urlsafe(32)
    now = _now()
    expires = now + timedelta(hours=ADMIN_SESSION_HOURS)
    db.execute("DELETE FROM admin_sessions WHERE expires_at < ?", (_iso(now),))
    db.execute("INSERT INTO admin_sessions (token_hash, user_id, created_at, last_seen_at, expires_at, ip, user_agent) "
               "VALUES (?,?,?,?,?,?,?)",
               (_hash_token(token), user["id"], _iso(now), _iso(now), _iso(expires), client_ip(request),
                (request.headers.get("user-agent") or "")[:200]), returning=False)
    db.execute("UPDATE portal_users SET last_login_at = ? WHERE id = ?", (_iso(now), user["id"]))
    response.set_cookie(COOKIE, token, max_age=int(ADMIN_SESSION_HOURS * 3600), path="/",
                        httponly=True, secure=_is_https(request), samesite="strict")


def end_session(request: Request) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        _gate_cache.pop(_hash_token(token), None)
        db.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (_hash_token(token),))


# The site-wide gate (main.py) checks the session on every request, and pages poll the API every few
# seconds, so a positive check is remembered briefly. Logout clears it at once; an admin removed with
# scripts/create_admin.py loses access within GATE_CACHE_SECONDS.
GATE_CACHE_SECONDS = 10
_gate_cache: dict[str, tuple[dict, float]] = {}


def gate_user(request: Request) -> dict | None:
    """Like session_user, with a short cache. Used only by the site-wide login gate."""
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 200:
        return None
    th = _hash_token(token)
    hit = _gate_cache.get(th)
    if hit and time.time() - hit[1] < GATE_CACHE_SECONDS:
        return hit[0]
    user = session_user(request)
    if user:
        _gate_cache[th] = (user, time.time())
    else:
        _gate_cache.pop(th, None)
    return user


def clear_gate_cache() -> None:
    _gate_cache.clear()


def clear_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(COOKIE, path="/", httponly=True, secure=_is_https(request), samesite="strict")


def session_user(request: Request) -> dict | None:
    """The signed-in account for this request (any role), or None. Expired sessions are removed."""
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 200:
        return None
    th = _hash_token(token)
    row = db.query_one(
        "SELECT s.token_hash, s.created_at AS s_created, s.last_seen_at, s.expires_at, "
        "u.id, u.email, u.role, u.active FROM admin_sessions s JOIN portal_users u ON u.id = s.user_id "
        "WHERE s.token_hash = ?", (th,))
    if not row:
        return None
    now = _now()
    last_seen = datetime.fromisoformat(row["last_seen_at"])
    if now >= datetime.fromisoformat(row["expires_at"]) or now - last_seen > timedelta(minutes=ADMIN_IDLE_MINUTES):
        db.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (th,))
        return None
    if (now - last_seen).total_seconds() > TOUCH_EVERY:
        db.execute("UPDATE admin_sessions SET last_seen_at = ? WHERE token_hash = ?", (_iso(now), th))
    return {"id": row["id"], "email": row["email"], "role": row["role"], "active": bool(row["active"]),
            "session_started": row["s_created"], "session_expires": row["expires_at"], "token_hash": th}


def is_admin(user: dict | None) -> bool:
    return bool(user) and user["role"] == "admin" and user["active"]


def require_admin(request: Request) -> dict:
    """FastAPI dependency for every admin API: 401 if not signed in, 403 if signed in but not an admin."""
    user = session_user(request)
    if not user:
        raise HTTPException(401, "Admin login required")
    if not is_admin(user):
        audit("access_denied", request, user["email"], f"{request.method} {request.url.path}")
        raise HTTPException(403, "This account is not authorized for admin access")
    if request.method not in SAFE_METHODS and not same_origin(request):
        audit("csrf_blocked", request, user["email"], f"{request.method} {request.url.path}")
        raise HTTPException(403, "Request did not come from this site")
    return user


def startup_check() -> None:
    n = db.query_one("SELECT COUNT(*) AS n FROM portal_users WHERE role = 'admin' AND active = 1")["n"]
    if ADMIN_AUTH_PROVIDER == "supabase" and not (SUPABASE_URL and SUPABASE_SERVICE_KEY):
        log.error("ADMIN_AUTH_PROVIDER=supabase needs SUPABASE_URL and SUPABASE_SERVICE_KEY: admin login will fail.")
    log.info("Admin login: %s provider, %d active admin(s)%s", ADMIN_AUTH_PROVIDER, n,
             "" if n else ". Create one with: python scripts/create_admin.py you@example.org")
