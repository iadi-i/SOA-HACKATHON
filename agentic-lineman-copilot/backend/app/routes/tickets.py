from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from .. import agents, database as db
from ..auth import require_reviewer
from ..config import MAX_PHOTO_BYTES

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject", "escalate"]
    note: str = Field("", max_length=500)


def _get(ticket_id: int) -> dict:
    t = db.query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    if not t:
        raise HTTPException(404, f"Ticket {ticket_id} not found")
    return t


@router.get("")
def list_tickets(status: str | None = Query(None)):
    if status:
        statuses = [s.strip() for s in status.split(",")]
        bad = [s for s in statuses if s not in db.VALID_TICKET_STATUSES]
        if bad:
            raise HTTPException(422, f"Unknown status {bad}; valid: {db.VALID_TICKET_STATUSES}")
        marks = ",".join("?" * len(statuses))
        rows = db.query_all(f"SELECT * FROM tickets WHERE status IN ({marks}) ORDER BY updated_at DESC", statuses)
    else:
        rows = db.query_all("SELECT * FROM tickets ORDER BY id DESC")
    maps = db.lookup_maps()
    return [db.ticket_to_dict(r, maps) for r in rows]


@router.get("/{ticket_id}")
def get_ticket(ticket_id: int):
    t = db.ticket_to_dict(_get(ticket_id))
    t["history"] = db.query_all("SELECT event, detail, created_at FROM ticket_events WHERE ticket_id = ? ORDER BY id",
                                (ticket_id,))
    return t


@router.post("/{ticket_id}/review", dependencies=[Depends(require_reviewer)])
def review(ticket_id: int, body: ReviewIn):
    t = _get(ticket_id)
    if t["status"] != "pending_review":
        raise HTTPException(409, f"Ticket is '{t['status']}', only 'pending_review' tickets can be reviewed")
    return agents.apply_review(ticket_id, body.decision, body.note.strip())


@router.post("/{ticket_id}/simulate-photo", dependencies=[Depends(require_reviewer)])
async def simulate_photo(ticket_id: int, file: UploadFile = File(...)):
    """Demo fallback: upload a photo from the browser as if the lineman had sent it on Telegram."""
    t = _get(ticket_id)
    if t["status"] not in ("assigned", "awaiting_photo", "retake"):
        raise HTTPException(409, f"Ticket is '{t['status']}', it is not waiting for a photo")
    data = await file.read(MAX_PHOTO_BYTES + 1)
    try:
        suggestion = agents.verification_agent(ticket_id, data, source="browser upload (simulated Telegram)")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True, "ai_suggestion": suggestion}


@router.post("/{ticket_id}/resend", dependencies=[Depends(require_reviewer)])
def resend(ticket_id: int):
    """Retry sending the work order on Telegram (e.g. after the lineman pressed Start)."""
    t = _get(ticket_id)
    if t["status"] != "assigned":
        raise HTTPException(409, "Only 'assigned' tickets can be re-sent")
    return {"sent": agents.deliver_ticket(ticket_id)}
