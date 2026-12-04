"""Agentic Lineman Copilot - FastAPI entry point.

Serves the REST API under /api, repair photos under /photos (local mode) and
the plain HTML/CSS/JS frontend from ../frontend at "/". One process = whole app.

Local:   uvicorn app.main:app --reload --port 8000          (from backend/)
Live:    uvicorn app.main:app --host 0.0.0.0 --port $PORT   (see render.yaml)
"""
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import admin_auth, database, seed, simulator, storage, telegram_bot, weather
from .config import CORS_ORIGINS, FRONTEND_DIR, PHOTOS_DIR, REVIEW_PIN_REQUIRED, REVIEWER_PIN, validate_runtime_config
from .routes import admin, system, tickets, transformers, weather as weather_routes

# Windows consoles default to cp1252; log lines may contain Odia/Hindi or symbols.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)-10s %(levelname)-7s %(message)s")
log = logging.getLogger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_runtime_config()
    database.init_db()
    seed.seed_if_empty()
    storage.init()
    admin_auth.startup_check()
    if REVIEW_PIN_REQUIRED and database.IS_PG and len(REVIEWER_PIN) < 8:
        log.warning("REVIEWER_PIN is short. Use 8+ characters on a public deployment.")
    simulator.start()
    telegram_bot.start()
    weather.start()
    yield
    simulator.stop()
    telegram_bot.stop()
    weather.stop()


app = FastAPI(title="Agentic Lineman Copilot", version="2.0", lifespan=lifespan,
              description="TX-ELE-01: IoT-based predictive health monitoring for distribution transformers")

# Any localhost port is allowed so the pages also work from VS Code Live Server etc.
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=False,
                   allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                   allow_methods=["*"], allow_headers=["*"])

@app.middleware("http")
async def revalidate_static(request, call_next):
    """Make browsers re-check pages, CSS and JS on every load (cheap 304 via ETag),
    so a new deploy shows up immediately instead of an old cached copy."""
    response = await call_next(request)
    if not request.url.path.startswith(("/api", "/photos")):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


# Admin pages and APIs: never cached (so Back after logout cannot show them), never framed.
ADMIN_PATHS = ("/admin", "/api/admin", "/admin-login.html", "/js/admin-login.js")
ADMIN_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
             "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
             "frame-ancestors 'none'")


@app.middleware("http")
async def admin_security_headers(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(ADMIN_PATHS):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = ADMIN_CSP
    return response


# ------------------------------------------------------------------ site-wide login gate
# The whole website is for signed-in administrators only. Every request is checked here, on the
# server, before any page, file or API answers: not signed in -> pages redirect to the admin login,
# everything else gets 401. Only the login page itself (and the files it needs) is open.
OPEN_PATHS = {
    "/admin-login.html", "/js/admin-login.js", "/css/style.css", "/css/admin.css",
    "/img/logo.svg", "/img/grid-skyline.svg", "/favicon.ico",
    "/api/health",                                   # Render health check
    "/api/admin/login", "/api/admin/logout",
}
LOGIN_URL = "/admin-login.html"


def _is_page(path: str) -> bool:
    last = path.rsplit("/", 1)[-1]
    return path == "/" or last.endswith(".html") or ("." not in last and not path.startswith(("/api/", "/photos/")))


@app.middleware("http")
async def require_login_everywhere(request: Request, call_next):
    path = request.url.path
    if path in OPEN_PATHS or request.method == "OPTIONS":
        return await call_next(request)
    user = await run_in_threadpool(admin_auth.gate_user, request)
    if not admin_auth.is_admin(user):
        if user:   # signed in, but not an administrator
            return JSONResponse({"detail": "This account is not authorized for admin access"}, status_code=403)
        if request.method in ("GET", "HEAD") and _is_page(path):
            return RedirectResponse(LOGIN_URL, status_code=303, headers={"Cache-Control": "no-store"})
        return JSONResponse({"detail": "Admin login required"}, status_code=401, headers={"Cache-Control": "no-store"})
    if request.method not in admin_auth.SAFE_METHODS and not admin_auth.same_origin(request):
        return JSONResponse({"detail": "Request did not come from this site"}, status_code=403)
    response = await call_next(request)
    if _is_page(path):   # pages of a signed-in session: never cached, so Back after logout shows nothing
        response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


app.include_router(admin.api)
app.include_router(admin.pages)
app.include_router(transformers.router)
app.include_router(tickets.router)
app.include_router(weather_routes.router)
app.include_router(system.router)


@app.get("/api/health")
def health():
    return {"ok": True}


app.mount("/photos", StaticFiles(directory=PHOTOS_DIR), name="photos")
# Must be last: everything that is not /api or /photos is the static website.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    log.warning("Frontend folder %s not found; only the API is served.", FRONTEND_DIR)
