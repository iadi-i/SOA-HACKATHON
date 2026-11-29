"""Repair-photo storage: Supabase Storage in production, local folder in dev.

Supabase mode uses the Storage REST API with the service-role key (server side
only). Photos go into a public bucket under random, unguessable names so the
browser can show them by URL without any key.
"""
import logging

import requests

from .config import PHOTOS_DIR, SUPABASE_BUCKET, SUPABASE_SERVICE_KEY, SUPABASE_URL

log = logging.getLogger("storage")

USE_SUPABASE = bool(SUPABASE_URL and SUPABASE_SERVICE_KEY)
CONTENT_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _headers(extra: dict | None = None) -> dict:
    return {"Authorization": f"Bearer {SUPABASE_SERVICE_KEY}", "apikey": SUPABASE_SERVICE_KEY, **(extra or {})}


def init() -> None:
    """Create the bucket on first start (ignored if it already exists)."""
    if not USE_SUPABASE:
        log.info("Photos stored locally in %s", PHOTOS_DIR)
        return
    try:
        r = requests.post(f"{SUPABASE_URL}/storage/v1/bucket", headers=_headers(),
                          json={"id": SUPABASE_BUCKET, "name": SUPABASE_BUCKET, "public": True,
                                "file_size_limit": 10 * 1024 * 1024,
                                "allowed_mime_types": list(CONTENT_TYPES.values())}, timeout=15)
        if r.ok:
            log.info("Created Supabase Storage bucket '%s'", SUPABASE_BUCKET)
        elif "already exists" in r.text.lower() or r.status_code == 409:
            log.info("Using Supabase Storage bucket '%s'", SUPABASE_BUCKET)
        else:
            log.warning("Could not create bucket '%s': HTTP %s %s", SUPABASE_BUCKET, r.status_code, r.text[:200])
    except requests.RequestException as e:
        log.warning("Supabase Storage unreachable at startup: %s", type(e).__name__)


def save_photo(name: str, data: bytes, ext: str) -> None:
    """Store bytes under `name`. Raises RuntimeError if the upload fails."""
    if not USE_SUPABASE:
        (PHOTOS_DIR / name).write_bytes(data)
        return
    try:
        r = requests.post(f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{name}",
                          headers=_headers({"Content-Type": CONTENT_TYPES[ext], "x-upsert": "false"}),
                          data=data, timeout=30)
    except requests.RequestException as e:
        raise RuntimeError(f"photo upload failed ({type(e).__name__})") from e
    if not r.ok:
        raise RuntimeError(f"photo upload failed (HTTP {r.status_code}: {r.text[:120]})")


def photo_url(name: str | None) -> str | None:
    if not name:
        return None
    if USE_SUPABASE:
        return f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{name}"
    return f"/photos/{name}"
