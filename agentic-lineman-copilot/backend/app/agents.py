"""Agentic orchestration layer: five cooperating, rule-based agents.

    1. Risk Agent          - evaluates the transformer that crossed the threshold
    2. Planner Agent       - ranks every flagged transformer into a maintenance queue
    3. Work-Order Agent    - creates the ticket (WO number, fault, priority, tools/spares)
    4. Messaging Agent     - writes Odia / Hindi / English instructions, sends via Telegram
    5. Verification Agent  - receives the repair photo, runs an AI pre-check, queues for HUMAN review

Every step writes to `agent_log` (GET /api/agent-log) so the UI can animate the flow.

# LLM-PLUG-IN POINT ----------------------------------------------------------
# Each agent is a plain function with dict in / dict out. To make one "smarter",
# call an LLM inside it (e.g. have the Planner explain its ranking, or the
# Work-Order agent pick spares from an inventory) and keep the same return shape.
# See `_llm_hook()` below.
# ---------------------------------------------------------------------------
"""
import json
import logging
import math
import threading
import time
import uuid
from datetime import datetime

from . import database as db, messages, risk, storage, telegram_bot, vision
from .config import AGENT_STEP_DELAY, CROP_SEASON, MAX_PHOTO_BYTES

log = logging.getLogger("agents")

TOOLS_BY_FAULT = {
    "Moisture or low-energy discharge": ["New silica gel breather", "Oil sample kit", "Transformer oil (top-up, 20 L)"],
    "Overload": ["Clamp meter", "IR thermometer", "Spare LT fuse set", "Load balancing jumpers"],
    "Partial discharge": ["Insulation resistance tester (Megger)", "Cleaning cloth and solvent", "Spare HV bushing",
                          "Oil sample kit"],
    "Arcing": ["Insulated gloves and PPE", "Earthing / discharge rod", "Insulation resistance tester (Megger)",
               "Oil sample kit"],
    "Severe overheating": ["IR thermometer", "Torque wrench and lugs", "Spare tap-changer contacts", "Oil sample kit"],
    "Moderate overheating": ["IR thermometer", "Torque wrench and lugs", "Oil sample kit"],
    "Under observation": ["IR thermometer", "Clamp meter", "Oil sample kit"],
}
AGENT_NAMES = ["Risk Agent", "Planner Agent", "Work-Order Agent", "Messaging Agent", "Verification Agent"]

_running: set[str] = set()
_running_lock = threading.Lock()


def _llm_hook(agent: str, payload: dict) -> str | None:
    """Optional LLM enrichment. Return extra text to append to the log, or None.

    Example (not enabled, no paid API is required for the demo):
        from anthropic import Anthropic
        return Anthropic().messages.create(model="claude-sonnet-5-5", max_tokens=200,
            messages=[{"role": "user", "content": f"As the {agent}, explain: {payload}"}]).content[0].text
    """
    return None


def log_step(agent: str, message: str, run_id: str | None = None, step: int | None = None,
             transformer_id: str | None = None, ticket_id: int | None = None) -> None:
    db.execute("INSERT INTO agent_log (run_id, step, agent, message, transformer_id, ticket_id, created_at)"
               " VALUES (?,?,?,?,?,?,?)", (run_id, step, agent, message, transformer_id, ticket_id, db.now_iso()))
    log.info("[%s] %s", agent, message)


def haversine_km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def nearest_lineman(tx: dict) -> tuple[dict, float]:
    # Prefer linemen linked to Telegram, so someone who has left (unlinked) gets no new work.
    everyone = db.query_all("SELECT * FROM linemen")
    pool = [lm for lm in everyone if lm["telegram_chat_id"]] or everyone
    best = min(pool,
               key=lambda lm: haversine_km(tx["lat"], tx["lng"], lm["base_lat"], lm["base_lng"]))
    return best, haversine_km(tx["lat"], tx["lng"], best["base_lat"], best["base_lng"])


def priority_for(risk_score: float, consumers: int) -> str:
    if risk_score >= 85 or (risk_score >= 70 and consumers >= 500):
        return "P1"
    return "P2" if risk_score >= 70 else "P3"


# ------------------------------------------------------------------ 1. Risk

def risk_agent(tx: dict, run_id: str) -> dict:
    ev = risk.evaluate(tx)
    top = " ".join(ev["reasons"][:2]) or "no single dominant signal"
    log_step("Risk Agent", f"{tx['id']} ({tx['village']}) risk {ev['risk_score']:.0f}/100 -> {ev['status']}. "
             f"Likely fault: {ev['likely_fault']}. {top}", run_id, 1, tx["id"])
    return ev


# --------------------------------------------------------------- 2. Planner

def rank_queue(focus_tx_id: str | None = None) -> list[dict]:
    """Rank flagged transformers (Watch/Critical) by urgency. Used by the agent and GET /api/queue."""
    txs = db.query_all("SELECT * FROM transformers WHERE status IN ('Watch','Critical') OR id = ?",
                       (focus_tx_id or "",))
    if not txs:
        return []
    max_cons = max(t["consumers_served"] for t in db.query_all("SELECT consumers_served FROM transformers"))
    queue = []
    for t in txs:
        lm, dist = nearest_lineman(t)
        crop = bool(CROP_SEASON and t["agri_feeder"])
        score = (0.50 * t["risk_score"]
                 + 25 * t["consumers_served"] / max_cons
                 + 15 * (1 - min(dist, 40) / 40)
                 + (10 if crop else 0))
        reason = (f"risk {t['risk_score']:.0f}, {t['consumers_served']} consumers, {dist:.1f} km from "
                  f"{lm['name'].split()[0]}" + (", irrigation-season feeder" if crop else ""))
        queue.append({"transformer_id": t["id"], "village": t["village"], "risk_score": t["risk_score"],
                      "status": t["status"], "likely_fault": t["likely_fault"], "score": round(score, 1),
                      "lineman_id": lm["id"], "lineman_name": lm["name"], "distance_km": round(dist, 1),
                      "crop_season": crop, "reason": reason,
                      "has_open_ticket": db.open_ticket_for_transformer(t["id"]) is not None})
    queue.sort(key=lambda q: q["score"], reverse=True)
    for i, q in enumerate(queue, 1):
        q["rank"] = i
    return queue


def planner_agent(tx: dict, run_id: str) -> dict:
    queue = rank_queue(tx["id"])
    mine = next(q for q in queue if q["transformer_id"] == tx["id"])
    summary = " | ".join(f"#{q['rank']} {q['transformer_id']} ({q['score']:.0f})" for q in queue[:4])
    log_step("Planner Agent", f"Queue: {summary}. {tx['id']} ranked #{mine['rank']} because {mine['reason']}. "
             f"Assigned to {mine['lineman_name']}.", run_id, 2, tx["id"])
    return {"queue": queue, "entry": mine}


# ------------------------------------------------------------ 3. Work order

def work_order_agent(tx: dict, ev: dict, plan: dict, run_id: str) -> int:
    fault = ev["likely_fault"] if ev["likely_fault"] in TOOLS_BY_FAULT else "Under observation"
    tools = TOOLS_BY_FAULT[fault]
    prio = priority_for(ev["risk_score"], tx["consumers_served"])
    lm_id = plan["entry"]["lineman_id"]
    lm = db.query_one("SELECT * FROM linemen WHERE id = ?", (lm_id,))
    now = db.now_iso()
    tid = db.execute(
        "INSERT INTO tickets (transformer_id, lineman_id, priority, likely_fault, risk_at_creation, tools_and_spares,"
        " language, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (tx["id"], lm_id, prio, fault, ev["risk_score"], json.dumps(tools), messages.lang_of(lm), "assigned", now, now))
    wo = f"WO-{datetime.now():%Y%m%d}-{tid:04d}"
    db.update_row("tickets", "id", tid, {"wo_number": wo})
    db.add_ticket_event(tid, "created", f"{wo} {prio} {fault}")
    log_step("Work-Order Agent", f"{wo} created: {tx['id']} {tx['village']} ({tx['lat']:.4f}, {tx['lng']:.4f}), "
             f"{fault}, priority {prio}. Carry: {', '.join(tools)}.", run_id, 3, tx["id"], tid)
    return tid


# ------------------------------------------------------------- 4. Messaging

def messaging_agent(ticket_id: int, run_id: str) -> None:
    t = db.query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    tx = db.query_one("SELECT * FROM transformers WHERE id = ?", (t["transformer_id"],))
    texts = messages.build_work_message(tx, t["wo_number"], t["likely_fault"], t["priority"],
                                        json.loads(t["tools_and_spares"]))
    code = messages.LANG_CODE.get(t["language"], "en")
    db.update_row("tickets", "id", ticket_id, {"messages_json": json.dumps(texts, ensure_ascii=False),
                                               "message_text": texts[code]})
    deliver_ticket(ticket_id, run_id)


def deliver_ticket(ticket_id: int, run_id: str | None = None) -> bool:
    """Send the stored instruction to the lineman on Telegram. Safe to call again later (e.g. after /start)."""
    t = db.query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    lm = db.query_one("SELECT * FROM linemen WHERE id = ?", (t["lineman_id"],))
    texts = json.loads(t["messages_json"] or "{}")
    code = messages.LANG_CODE.get(t["language"], "en")
    # Only the language he chose: text first, then the same instruction as a voice message.
    body = f"🔧 {t['wo_number']} ({t['priority']})\n\n{texts.get(code) or texts.get('en', '')}"

    if not lm or not lm["telegram_chat_id"]:
        log_step("Messaging Agent", f"⚠ {lm['name'] if lm else 'Lineman'} has not linked Telegram yet. "
                 f"{t['wo_number']} kept as 'assigned'; it will be sent when he presses Start.",
                 run_id, 4, t["transformer_id"], ticket_id)
        return False
    if telegram_bot.send_message(lm["telegram_chat_id"], body):
        telegram_bot.send_voice_later(lm["telegram_chat_id"], texts.get(code) or texts.get("en", ""), t["language"])
        db.update_row("tickets", "id", ticket_id, {"telegram_sent": 1})
        db.set_ticket_status(ticket_id, "awaiting_photo")
        log_step("Messaging Agent", f"Sent {t['wo_number']} to {lm['name']} on Telegram in "
                 f"{t['language'].title()} (text + voice).", run_id, 4, t["transformer_id"], ticket_id)
        return True
    log_step("Messaging Agent", f"⚠ Telegram send failed for {t['wo_number']} "
             f"({telegram_bot.state.get('last_error') or 'bot disabled'}). Ticket stays 'assigned'.",
             run_id, 4, t["transformer_id"], ticket_id)
    return False


def reassign_open_tickets(from_id: int, to_id: int) -> int:
    """Move a lineman's open work orders to another lineman (e.g. after he leaves the job).
    Orders not yet done are re-sent in the new lineman's language; returns how many moved."""
    src = db.query_one("SELECT * FROM linemen WHERE id = ?", (from_id,))
    dst = db.query_one("SELECT * FROM linemen WHERE id = ?", (to_id,))
    if not src or not dst or from_id == to_id:
        raise ValueError("Choose two different linemen.")
    moved = 0
    for t in db.query_all("SELECT * FROM tickets WHERE lineman_id = ? AND status != 'closed'", (from_id,)):
        db.update_row("tickets", "id", t["id"], {"lineman_id": to_id, "language": messages.lang_of(dst),
                                                 "telegram_sent": 0, "updated_at": db.now_iso()})
        db.add_ticket_event(t["id"], "reassigned", f"{src['name']} → {dst['name']}")
        log_step("Planner Agent", f"{t['wo_number']} reassigned from {src['name']} to {dst['name']}.",
                 None, None, t["transformer_id"], t["id"])
        if t["status"] in ("assigned", "awaiting_photo", "retake"):   # still needs field work: send it to him
            db.set_ticket_status(t["id"], "assigned")
            deliver_ticket(t["id"])
        moved += 1
    return moved


# ---------------------------------------------------------- 5. Verification

def latest_ticket_awaiting_photo(lineman_id: int) -> dict | None:
    return db.query_one("SELECT * FROM tickets WHERE lineman_id = ? AND status IN ('awaiting_photo','retake','assigned')"
                        " ORDER BY CASE status WHEN 'assigned' THEN 1 ELSE 0 END, id DESC LIMIT 1", (lineman_id,))


def _image_ext(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    raise ValueError("file is not a JPEG, PNG or WEBP image")


def verification_agent(ticket_id: int, image: bytes, source: str = "telegram", caption: str = "") -> dict:
    """Store the repair photo, attach an AI suggestion and hand over to a human reviewer."""
    if not image:
        raise ValueError("empty file")
    if len(image) > MAX_PHOTO_BYTES:
        raise ValueError("photo larger than 10 MB")
    ext = _image_ext(image)
    t = db.query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    if not t:
        raise ValueError("ticket not found")

    fname = f"{t['transformer_id']}_{ticket_id}_{uuid.uuid4().hex}{ext}"  # unguessable public name
    try:
        storage.save_photo(fname, image, ext)
    except RuntimeError as e:
        log.warning("Photo storage failed for ticket %s: %s", ticket_id, e)
        raise ValueError("could not store the photo, please send it again") from e

    suggestion = vision.precheck(image, t["likely_fault"])  # suggestion only; a human decides
    db.set_ticket_status(ticket_id, "pending_review", photo_path=fname,
                         ai_suggestion=json.dumps(suggestion))
    db.add_ticket_event(ticket_id, "photo", f"via {source}" + (f": {caption}" if caption else ""))
    log_step("Verification Agent", f"Photo for {t['wo_number']} received via {source}. AI pre-check: "
             f"'{suggestion['label']}' ({suggestion['confidence']*100:.0f}%). Waiting for human review.",
             None, 5, t["transformer_id"], ticket_id)
    return suggestion


# --------------------------------------------------------- human review

def apply_review(ticket_id: int, decision: str, note: str = "") -> dict:
    t = db.query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    lm = db.query_one("SELECT * FROM linemen WHERE id = ?", (t["lineman_id"],))
    lang = messages.lang_of(lm) if lm else None
    wo = t["wo_number"]
    if decision == "approve":
        db.set_ticket_status(ticket_id, "closed", reviewer_note=note)
        text = messages.reply("closed", lang, wo=wo)
        from . import simulator  # repair verified -> clear the injected fault
        simulator.reset(t["transformer_id"])
    elif decision == "reject":
        db.set_ticket_status(ticket_id, "retake", reviewer_note=note)
        text = messages.reply("retake", lang, wo=wo) + (f"\n\nNote: {note}" if note else "")
    else:
        db.set_ticket_status(ticket_id, "escalated", reviewer_note=note)
        text = messages.reply("escalated", lang, wo=wo) + (f"\n\nNote: {note}" if note else "")
    sent = telegram_bot.send_message(lm["telegram_chat_id"] if lm else None, text)
    if sent:
        telegram_bot.send_voice_later(lm["telegram_chat_id"], text, lang)
    done = {"approve": "approved", "reject": "rejected", "escalate": "escalated"}[decision]
    log_step("Reviewer", f"{wo} {done} by human reviewer" + (f" ('{note}')" if note else "")
             + ("; lineman notified on Telegram." if sent else "; lineman not reachable on Telegram."),
             None, 6, t["transformer_id"], ticket_id)
    return {"status": db.query_one("SELECT status FROM tickets WHERE id = ?", (ticket_id,))["status"],
            "telegram_sent": sent}


# ------------------------------------------------------------- pipeline

def run_pipeline(tx_id: str) -> int | None:
    run_id = uuid.uuid4().hex[:8]
    try:
        tx = db.query_one("SELECT * FROM transformers WHERE id = ?", (tx_id,))
        ev = risk_agent(tx, run_id)
        _llm_hook("Risk Agent", ev)
        time.sleep(AGENT_STEP_DELAY)
        plan = planner_agent(tx, run_id)
        time.sleep(AGENT_STEP_DELAY)
        tid = work_order_agent(tx, ev, plan, run_id)
        time.sleep(AGENT_STEP_DELAY)
        messaging_agent(tid, run_id)
        log_step("Verification Agent", "Waiting for the lineman's repair photo on Telegram.", run_id, 5, tx_id, tid)
        return tid
    except Exception as e:
        log.exception("Pipeline failed for %s", tx_id)
        log_step("Orchestrator", f"Pipeline error for {tx_id}: {e}", run_id, None, tx_id)
        return None
    finally:
        with _running_lock:
            _running.discard(tx_id)


def trigger_pipeline(tx_id: str) -> bool:
    """Start the pipeline in the background unless one is already running for this transformer."""
    with _running_lock:
        if tx_id in _running:
            return False
        _running.add(tx_id)
    threading.Thread(target=run_pipeline, args=(tx_id,), name=f"pipeline-{tx_id}", daemon=True).start()
    return True
