"""Linemen, agent log, planner queue, stats and reviewer login."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from .. import agents, database as db, messages, storage, telegram_bot
from ..auth import require_reviewer, verify

router = APIRouter(prefix="/api", tags=["system"])


class PinIn(BaseModel):
    pin: str


@router.get("/linemen")
def list_linemen():
    rows = db.query_all("SELECT id, name, phone, language, chat_lang, base_village, linked_at, telegram_chat_id FROM linemen")
    for r in rows:
        r["linked"] = r.pop("telegram_chat_id") is not None  # chat ids stay server-side
        r["language"] = messages.lang_of(r)                    # the language he chose in Telegram, if any
        r["lang_chosen"] = bool(r.pop("chat_lang"))
        r["open_tickets"] = db.query_one(
            "SELECT COUNT(*) n FROM tickets WHERE lineman_id = ? AND status != 'closed'", (r["id"],))["n"]
    return rows


class ReassignIn(BaseModel):
    to_lineman_id: int


@router.post("/linemen/{lineman_id}/unlink", dependencies=[Depends(require_reviewer)])
def unlink_lineman(lineman_id: int):
    """Supervisor removes a lineman's Telegram link (e.g. he left the job). He is told on Telegram first."""
    result = telegram_bot.unlink_lineman(lineman_id, by="supervisor")
    if result is None:
        raise HTTPException(404, "Lineman not found")
    return result


@router.post("/linemen/{lineman_id}/reassign", dependencies=[Depends(require_reviewer)])
def reassign_lineman_tickets(lineman_id: int, body: ReassignIn):
    try:
        moved = agents.reassign_open_tickets(lineman_id, body.to_lineman_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"moved": moved}


@router.get("/agent-log")
def agent_log(limit: int = Query(60, ge=1, le=500), after_id: int = Query(0, ge=0)):
    return db.query_all("SELECT * FROM agent_log WHERE id > ? ORDER BY id DESC LIMIT ?", (after_id, limit))


@router.get("/queue")
def maintenance_queue():
    return agents.rank_queue()


@router.get("/stats")
def stats():
    today = datetime.now(timezone.utc).date().isoformat()
    # One round trip (matters when the database is a remote Supabase instance).
    c = db.query_one(
        "SELECT (SELECT COUNT(*) FROM transformers) AS monitored,"
        " (SELECT COUNT(*) FROM transformers WHERE status='Critical') AS critical,"
        " (SELECT COUNT(*) FROM transformers WHERE status='Watch') AS watch,"
        " (SELECT COUNT(*) FROM tickets WHERE status != 'closed') AS open_tickets,"
        " (SELECT COUNT(*) FROM tickets WHERE status='pending_review') AS pending_review,"
        " (SELECT COUNT(*) FROM tickets WHERE status='closed' AND updated_at >= ?) AS closed_today,"
        " (SELECT COUNT(*) FROM linemen WHERE telegram_chat_id IS NOT NULL) AS linemen_linked", (today,))
    return {
        **{k: int(v) for k, v in c.items()},
        "storage": {"database": "Supabase Postgres" if db.IS_PG else "SQLite (local)",
                    "photos": "Supabase Storage" if storage.USE_SUPABASE else "local folder"},
        "telegram": {"enabled": telegram_bot.state["enabled"], "running": telegram_bot.state["running"],
                     "bot_username": telegram_bot.state["bot_username"],
                     "last_error": telegram_bot.state["last_error"]},
    }


@router.post("/auth/verify")
def verify_pin(body: PinIn, request: Request):
    if not verify(body.pin, request):
        raise HTTPException(401, "Wrong PIN")
    return {"ok": True}
