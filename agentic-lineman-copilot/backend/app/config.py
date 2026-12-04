"""Central configuration, read from environment variables / backend/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


APP_ENV = os.getenv("APP_ENV", "development").strip().lower()

# Secrets (never sent to the frontend)
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
REVIEWER_PIN = os.getenv("REVIEWER_PIN", "1234").strip()
# Photo review is open (no PIN) by default. Set REVIEW_PIN_REQUIRED=true to ask reviewers for REVIEWER_PIN again.
REVIEW_PIN_REQUIRED = _bool("REVIEW_PIN_REQUIRED", False)

# Database: Supabase Postgres when DATABASE_URL is set, otherwise a local SQLite file.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "lineman.db"))

# Photos: Supabase Storage when SUPABASE_URL + SUPABASE_SERVICE_KEY are set, otherwise backend/photos/.
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "").strip()   # server-side only, never sent to the browser
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "repair-photos").strip()
PHOTOS_DIR = Path(os.getenv("PHOTOS_DIR", BASE_DIR / "photos"))
PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
MAX_PHOTO_BYTES = 10 * 1024 * 1024

# Plain HTML/CSS/JS frontend, served by FastAPI at "/"
FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR", BASE_DIR.parent / "frontend"))

# Frontend origins allowed by CORS (comma separated)
CORS_ORIGINS = [o.strip() for o in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

# Simulation / agent tuning
SIM_INTERVAL_SECONDS = float(os.getenv("SIM_INTERVAL_SECONDS", "2"))
RISK_TRIGGER = float(os.getenv("RISK_TRIGGER", "70"))
CROP_SEASON = _bool("CROP_SEASON", True)       # Kharif/Rabi irrigation season flag
AGENT_STEP_DELAY = float(os.getenv("AGENT_STEP_DELAY", "1.2"))  # seconds, so the UI can show each step
# Demo mode: critical faults start on their own (see simulator.py). Each one creates a real ticket and
# Telegram work order. Set AUTO_FAULTS=false to only get critical faults from the fault buttons.
AUTO_FAULTS = _bool("AUTO_FAULTS", True)
# Load, oil temperature, gases and moisture replay real transformer data (ETT + UK DGA datasets, see real_data.py).
# Set REAL_DATA=false to go back to fully simulated readings.
REAL_DATA = _bool("REAL_DATA", True)

# Live severe-weather watch (Open-Meteo, free, no key; see weather.py). Linemen near transformers in the
# path of a cyclone, storm or heavy rain get a Telegram warning.
WEATHER_ALERTS = _bool("WEATHER_ALERTS", True)
WEATHER_INTERVAL_MINUTES = int(os.getenv("WEATHER_INTERVAL_MINUTES", "15"))
WEATHER_HOURS = int(os.getenv("WEATHER_HOURS", "48"))   # how far ahead to look

# Voice messages on Telegram (see tts.py). Hindi and English use free neural voices.
# Odia needs Azure Speech (native or-IN neural voice): set AZURE_SPEECH_KEY + AZURE_SPEECH_REGION.
VOICE_MESSAGES = _bool("VOICE_MESSAGES", True)
AZURE_SPEECH_KEY = os.getenv("AZURE_SPEECH_KEY", "").strip()           # secret, server-side only
AZURE_SPEECH_REGION = os.getenv("AZURE_SPEECH_REGION", "centralindia").strip()

# Admin login (see admin_auth.py). Accounts are created only server-side with scripts/create_admin.py.
# "supabase": passwords are checked by Supabase Auth (needs SUPABASE_URL + SUPABASE_SERVICE_KEY).
# "local":    passwords are hashed with scrypt in the portal_users table (local development).
ADMIN_AUTH_PROVIDER = os.getenv("ADMIN_AUTH_PROVIDER", "supabase" if SUPABASE_URL and SUPABASE_SERVICE_KEY else "local").strip().lower()
ADMIN_SESSION_HOURS = float(os.getenv("ADMIN_SESSION_HOURS", "8"))       # absolute session lifetime
ADMIN_IDLE_MINUTES = float(os.getenv("ADMIN_IDLE_MINUTES", "60"))        # signed out after this long idle
# Extra origins allowed to send admin requests (comma separated). The site's own origin is always allowed.
ADMIN_ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in os.getenv("ADMIN_ALLOWED_ORIGINS", "").split(",") if o.strip()]


def validate_runtime_config() -> None:
    if APP_ENV != "production":
        return

    required = {
        "DATABASE_URL": DATABASE_URL,
        "SUPABASE_URL": SUPABASE_URL,
        "SUPABASE_SERVICE_KEY": SUPABASE_SERVICE_KEY,
        "TELEGRAM_BOT_TOKEN": TELEGRAM_BOT_TOKEN,
    }
    if REVIEW_PIN_REQUIRED:
        required["REVIEWER_PIN"] = REVIEWER_PIN
    if ADMIN_AUTH_PROVIDER not in ("supabase", "local"):
        raise RuntimeError("ADMIN_AUTH_PROVIDER must be 'supabase' or 'local'.")
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(f"Missing required production environment variables: {', '.join(missing)}")
    if REVIEW_PIN_REQUIRED and len(REVIEWER_PIN) < 8:
        raise RuntimeError("REVIEWER_PIN must be at least 8 characters in production.")
