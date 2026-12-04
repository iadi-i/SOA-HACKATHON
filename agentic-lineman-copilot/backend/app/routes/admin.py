"""Admin login, admin pages and admin-only APIs.

Every route below that is not the login itself depends on admin_auth.require_admin (APIs) or
checks the session the same way (pages), so typing a URL never skips the check.
There is deliberately no endpoint that creates accounts or changes roles.
"""
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from .. import admin_auth, agents, database as db, real_data, risk, simulator, storage, telegram_bot, weather
from ..auth import client_ip
from ..config import ADMIN_AUTH_PROVIDER, BASE_DIR, REAL_DATA, RISK_TRIGGER

log = logging.getLogger("admin")

PAGES_DIR = BASE_DIR / "admin_pages"          # outside frontend/, so the public static site cannot serve them
ASSETS = {"admin.js": "application/javascript"}   # admin.css is public (frontend/css), it holds no data
LOGIN_PAGE = "/admin-login.html"

api = APIRouter(prefix="/api/admin", tags=["admin"])
pages = APIRouter(tags=["admin pages"], include_in_schema=False)


class LoginIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)


# ------------------------------------------------------------------ login / logout
@api.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    if not admin_auth.same_origin(request):
        raise HTTPException(403, "Request did not come from this site")
    email = admin_auth.normalize_email(body.email)
    ip = client_ip(request)
    admin_auth.check_rate_limit(ip, email)             # 429 before any password is checked

    try:
        user = admin_auth.check_credentials(email, body.password)
    except admin_auth.AuthUnavailable as e:
        log.warning("Admin login unavailable: %s", e)
        raise HTTPException(503, "Sign-in service is unavailable. Try again shortly.")

    if user is None:
        admin_auth.record_failure(ip, email)
        admin_auth.audit("login_failed", request, email, "wrong email or password")
        raise HTTPException(401, "Invalid email or password.")
    if not admin_auth.is_admin({"role": user.get("role"), "active": bool(user.get("active"))}):
        admin_auth.record_failure(ip, email)
        why = "no portal account" if user.get("_unregistered") else f"role={user['role']} active={user['active']}"
        admin_auth.audit("login_denied", request, email, why)
        raise HTTPException(403, "This account is not authorized for admin access.")

    admin_auth.clear_failures(email)
    admin_auth.create_session(response, request, user)
    admin_auth.audit("login_success", request, user["email"])
    return {"ok": True, "redirect": "/admin/dashboard"}


@api.post("/logout")
def logout(request: Request, response: Response):
    # Logging out must always work, so no admin check, but only from this site (no forced logout).
    if not admin_auth.same_origin(request):
        raise HTTPException(403, "Request did not come from this site")
    user = admin_auth.session_user(request)
    admin_auth.end_session(request)
    admin_auth.clear_cookie(response, request)
    if user:
        admin_auth.audit("logout", request, user["email"])
    return {"ok": True}


# ------------------------------------------------------------------ admin APIs
@api.get("/me")
def me(user: dict = Depends(admin_auth.require_admin)):
    return {"email": user["email"], "role": user["role"], "session_started": user["session_started"],
            "session_expires": user["session_expires"], "auth_provider": ADMIN_AUTH_PROVIDER}


@api.get("/overview")
def overview(_: dict = Depends(admin_auth.require_admin)):
    """Everything on the admin dashboard, computed from the live database and services (nothing made up)."""
    txs = db.query_all("SELECT * FROM transformers ORDER BY risk_score DESC, id")
    open_tickets = db.open_ticket_ids_by_transformer()
    rows = []
    for t in txs:
        ev = risk.evaluate(t)
        wx = weather.for_transformer(t["id"])
        rows.append({
            "id": t["id"], "village": t["village"], "capacity_kva": t["capacity_kva"],
            "consumers_served": t["consumers_served"], "status": t["status"], "risk_score": t["risk_score"],
            "failure_prob_30d": ev["failure_prob_30d"], "likely_fault": t["likely_fault"],
            "active_fault": t["active_fault"], "reasons": ev["reasons"], "explanation": ev["explanation"],
            "oil_temp": t["oil_temp"], "load_current": t["load_current"],
            "rated_current": round(risk.rated_current(t["capacity_kva"]), 1),
            "h2": t["h2"], "c2h2": t["c2h2"], "moisture_ppm": t["moisture_ppm"], "pd_level": t["pd_level"],
            "updated_at": t["updated_at"], "open_ticket_id": open_tickets.get(t["id"]),
            "weather_hazard": wx.get("hazard") if wx else None, "weather_severity": wx.get("severity") if wx else None,
            "data": ("live sensor" if t["id"] in simulator._manual_ids
                     else "real dataset replay" if REAL_DATA and real_data.available() else "simulated"),
        })
    n = len(rows)
    c = db.query_one(
        "SELECT (SELECT COUNT(*) FROM tickets WHERE status != 'closed') AS open_tickets,"
        " (SELECT COUNT(*) FROM tickets WHERE status='pending_review') AS pending_review,"
        " (SELECT COUNT(*) FROM tickets WHERE status='escalated') AS escalated,"
        " (SELECT COUNT(*) FROM tickets) AS tickets_total,"
        " (SELECT COUNT(*) FROM linemen) AS linemen,"
        " (SELECT COUNT(*) FROM linemen WHERE telegram_chat_id IS NOT NULL) AS linemen_linked")
    w = weather.state
    return {
        "summary": {
            "monitored": n,
            "healthy": sum(r["status"] == "Healthy" for r in rows),
            "watch": sum(r["status"] == "Watch" for r in rows),
            "critical": sum(r["status"] == "Critical" for r in rows),
            "high_risk": sum((r["risk_score"] or 0) >= RISK_TRIGGER for r in rows),
            "risk_trigger": RISK_TRIGGER,
            "avg_risk": round(sum(r["risk_score"] or 0 for r in rows) / n, 1) if n else None,
            "max_failure_prob": max((r["failure_prob_30d"] for r in rows), default=None),
            "faults_detected": sum(r["likely_fault"] not in (None, "None") for r in rows),
            "active_faults": sum(bool(r["active_fault"]) for r in rows),
            **{k: int(v) for k, v in c.items()},
        },
        "transformers": rows,
        "weather": {"enabled": w["enabled"], "checked_at": w["checked_at"], "test": bool(w["test"]),
                    "alerts": w["alerts"], "district": w["district"], "source": w["source"]},
        "activity": db.query_all("SELECT id, agent, message, transformer_id, ticket_id, created_at "
                                 "FROM agent_log ORDER BY id DESC LIMIT 30"),
        "system": {"database": "Supabase Postgres" if db.IS_PG else "SQLite (local)",
                   "photos": "Supabase Storage" if storage.USE_SUPABASE else "local folder",
                   "telegram": "running" if telegram_bot.state["running"] else
                               ("enabled, not running" if telegram_bot.state["enabled"] else "off"),
                   "real_data": real_data.signals() if REAL_DATA else [],
                   "auth_provider": ADMIN_AUTH_PROVIDER},
    }


@api.get("/audit")
def audit_log(_: dict = Depends(admin_auth.require_admin)):
    return db.query_all("SELECT id, email, event, ip, detail, created_at FROM admin_audit_log ORDER BY id DESC LIMIT 50")


@api.post("/sessions/revoke-others")
def revoke_other_sessions(request: Request, user: dict = Depends(admin_auth.require_admin)):
    db.execute("DELETE FROM admin_sessions WHERE user_id = ? AND token_hash != ?", (user["id"], user["token_hash"]))
    admin_auth.clear_gate_cache()
    admin_auth.audit("sessions_revoked", request, user["email"], "all other sessions")
    return {"ok": True}


@api.post("/transformers/reset-all")
def reset_all(request: Request, user: dict = Depends(admin_auth.require_admin)):
    """Clear every injected test fault and return all simulated transformers to normal readings."""
    ids = [t["id"] for t in db.query_all("SELECT id FROM transformers")]
    for tx_id in ids:
        simulator.reset(tx_id)
    agents.log_step("Admin", f"All {len(ids)} transformers reset to normal readings by an administrator.")
    admin_auth.audit("reset_all_transformers", request, user["email"], f"{len(ids)} transformers")
    return {"ok": True, "reset": len(ids)}


# ------------------------------------------------------------------ admin pages
PAGE_HEADERS = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}

FORBIDDEN_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Access denied · Bidyut Rakshak</title>
<link rel="stylesheet" href="/css/style.css"><link rel="stylesheet" href="/css/admin.css"></head>
<body class="admin-auth"><main class="auth-wrap"><div class="card auth-card" style="text-align:center">
<h1 style="margin:8px 0">403 · Access denied</h1>
<p class="muted">This account is signed in but is not an authorized administrator.</p>
<p><a class="btn btn-ghost" href="/admin-login.html">Back to admin login</a></p></div></main></body></html>"""


def _gate(request: Request):
    """None if the visitor is an admin, otherwise the redirect (not signed in) or 403 page to send."""
    user = admin_auth.session_user(request)
    if not user:
        return RedirectResponse(LOGIN_PAGE, status_code=303, headers=PAGE_HEADERS)
    if not admin_auth.is_admin(user):
        admin_auth.audit("access_denied", request, user["email"], request.url.path)
        return HTMLResponse(FORBIDDEN_HTML, status_code=403, headers=PAGE_HEADERS)
    return None


@pages.get("/admin")
@pages.get("/admin/")
def admin_root():
    return RedirectResponse("/admin/dashboard", status_code=303, headers=PAGE_HEADERS)


@pages.get("/admin/dashboard")
def admin_dashboard(request: Request):
    denied = _gate(request)
    if denied:
        return denied
    return FileResponse(PAGES_DIR / "dashboard.html", media_type="text/html", headers=PAGE_HEADERS)


@pages.get("/admin/assets/{name}")
def admin_asset(name: str, request: Request):
    if name not in ASSETS:
        raise HTTPException(404)
    denied = _gate(request)
    if denied:
        raise HTTPException(401 if isinstance(denied, RedirectResponse) else 403)
    return FileResponse(Path(PAGES_DIR / name), media_type=ASSETS[name], headers=PAGE_HEADERS)
