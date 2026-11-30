"""Telegram field channel: plain Bot API over HTTPS with long polling.

No webhook or public URL is needed: a daemon thread calls getUpdates in a loop.
Every network call is wrapped so Telegram errors are logged, never raised into
the server. If TELEGRAM_BOT_TOKEN is missing the bot is simply disabled and the
demo still works through POST /api/tickets/{id}/simulate-photo.
"""
import logging
import threading
import time

import requests

from . import database as db, messages
from .config import TELEGRAM_BOT_TOKEN

log = logging.getLogger("telegram")

API = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
FILE_API = f"https://api.telegram.org/file/bot{TELEGRAM_BOT_TOKEN}"

state = {"enabled": bool(TELEGRAM_BOT_TOKEN), "running": False, "bot_username": None, "last_error": None}
_stop = threading.Event()


def _call(method: str, http_timeout: float = 15, **params) -> dict | None:
    """POST a Bot API method. Returns the `result` field, or None on any failure.

    `http_timeout` is the network timeout. It must not be called `timeout`,
    because getUpdates has its own Bot API parameter named `timeout`.
    """
    if not state["enabled"]:
        return None
    try:
        r = requests.post(f"{API}/{method}", json=params, timeout=http_timeout)
        data = r.json()
        if not data.get("ok"):
            state["last_error"] = f"{method}: {data.get('description')}"
            log.warning("Telegram %s failed: %s", method, data.get("description"))
            return None
        return data["result"]
    except (requests.RequestException, ValueError) as e:
        # Strip the URL (it contains the token) from the logged error.
        state["last_error"] = f"{method}: {type(e).__name__}"
        log.warning("Telegram %s error: %s", method, type(e).__name__)
        return None


def send_message(chat_id: int | None, text: str, reply_markup: dict | None = None) -> bool:
    if not chat_id:
        return False
    params = {"chat_id": chat_id, "text": text[:4000]}
    if reply_markup:
        params["reply_markup"] = reply_markup
    return _call("sendMessage", **params) is not None


YES_NO_KEYBOARD = {"keyboard": [[{"text": "✅ YES"}, {"text": "❌ NO"}]], "resize_keyboard": True, "one_time_keyboard": True}
REMOVE_KEYBOARD = {"remove_keyboard": True}
YES_WORDS = {"yes", "y", "✅ yes", "haan", "ha", "हाँ", "हां", "ହଁ"}
NO_WORDS = {"no", "n", "❌ no", "nahi", "नहीं", "ନା"}
STOP_CONFIRM_SECONDS = 300
_pending_stop: dict[int, float] = {}   # chat_id -> time /stop was sent, waiting for YES / NO


def unlink_lineman(lineman_id: int, by: str = "lineman") -> dict | None:
    """Disconnect a lineman's Telegram chat. `by` is "lineman" (/stop) or "supervisor" (web button).
    Returns {name, was_linked, open_tickets}, or None if there is no such lineman."""
    lm = db.query_one("SELECT * FROM linemen WHERE id = ?", (lineman_id,))
    if not lm:
        return None
    chat_id = lm["telegram_chat_id"]
    open_n = db.query_one("SELECT COUNT(*) AS n FROM tickets WHERE lineman_id = ? AND status != 'closed'", (lineman_id,))["n"]
    if chat_id:
        if by == "supervisor":   # tell him before the chat id is forgotten
            send_message(chat_id, messages.reply("removed_by_supervisor", lm["language"]), REMOVE_KEYBOARD)
        db.update_row("linemen", "id", lineman_id, {"telegram_chat_id": None, "linked_at": None})
        _pending_stop.pop(chat_id, None)
        who = "sent /stop" if by == "lineman" else "was unlinked by the supervisor"
        extra = f" {open_n} open work order(s) need a new lineman." if open_n else ""
        db.execute("INSERT INTO agent_log (agent, message, created_at) VALUES (?,?,?)",
                   ("Telegram", f"{lm['name']} {who}; Telegram unlinked.{extra}", db.now_iso()))
    return {"name": lm["name"], "was_linked": bool(chat_id), "open_tickets": open_n}


def download_file(file_id: str) -> bytes | None:
    info = _call("getFile", file_id=file_id)
    if not info or "file_path" not in info:
        return None
    try:
        r = requests.get(f"{FILE_API}/{info['file_path']}", timeout=30)
        r.raise_for_status()
        return r.content
    except requests.RequestException as e:
        log.warning("Telegram file download failed: %s", type(e).__name__)
        return None


# ----------------------------------------------------------------- handlers

def _lineman_by_chat(chat_id: int) -> dict | None:
    return db.query_one("SELECT * FROM linemen WHERE telegram_chat_id = ?", (chat_id,))


def _link(lineman: dict, chat_id: int) -> None:
    db.execute("UPDATE linemen SET telegram_chat_id = NULL WHERE telegram_chat_id = ?", (chat_id,))
    db.update_row("linemen", "id", lineman["id"], {"telegram_chat_id": chat_id, "linked_at": db.now_iso()})
    db.execute("INSERT INTO agent_log (agent, message, created_at) VALUES (?,?,?)",
               ("Telegram", f"{lineman['name']} linked Telegram chat (pressed Start).", db.now_iso()))


def _handle_start(chat_id: int, first_name: str, arg: str) -> None:
    lineman = None
    if arg.isdigit():
        lineman = db.query_one("SELECT * FROM linemen WHERE id = ?", (int(arg),))
    if not lineman and first_name:
        for lm in db.query_all("SELECT * FROM linemen"):
            if lm["name"].split()[0].lower() == first_name.strip().lower():
                lineman = lm
                break
    if not lineman:
        lineman = _lineman_by_chat(chat_id)  # already linked earlier
    if not lineman:
        roster = "\n".join(f"  {lm['id']} - {lm['name']}" for lm in db.query_all("SELECT id, name FROM linemen"))
        send_message(chat_id, messages.reply("unknown_user", None, roster=roster))
        return

    _link(lineman, chat_id)
    send_message(chat_id, messages.reply("welcome", lineman["language"], name=lineman["name"].split()[0]))

    # Deliver any work orders that were waiting because he was not linked yet.
    from . import agents  # local import avoids a circular import at module load
    for t in db.query_all("SELECT id FROM tickets WHERE lineman_id = ? AND status = 'assigned'", (lineman["id"],)):
        agents.deliver_ticket(t["id"])


def _handle_photo(chat_id: int, msg: dict) -> None:
    lineman = _lineman_by_chat(chat_id)
    if not lineman:
        send_message(chat_id, "Please press Start (/start) first so I know who you are.")
        return
    from . import agents
    ticket = agents.latest_ticket_awaiting_photo(lineman["id"])
    if not ticket:
        send_message(chat_id, messages.reply("no_ticket", lineman["language"]))
        return

    if msg.get("photo"):
        best = max(msg["photo"], key=lambda p: (p.get("file_size") or 0, p.get("width", 0) * p.get("height", 0)))
        file_id = best["file_id"]
    else:  # image sent "as file"
        file_id = msg["document"]["file_id"]

    content = download_file(file_id)
    if not content:
        send_message(chat_id, "Sorry, I could not download the photo. Please send it again.")
        return
    try:
        agents.verification_agent(ticket["id"], content, source="telegram", caption=msg.get("caption") or "")
    except ValueError as e:
        send_message(chat_id, f"Photo rejected: {e}")
        return
    send_message(chat_id, messages.reply("photo_received", lineman["language"]))


def _handle_stop(chat_id: int) -> None:
    """/stop: ask the lineman to confirm before unlinking (a mis-tap must not cut him off)."""
    lineman = _lineman_by_chat(chat_id)
    if not lineman:
        send_message(chat_id, "This phone is not linked to any lineman. Press /start to link it.", REMOVE_KEYBOARD)
        return
    _pending_stop[chat_id] = time.time()
    send_message(chat_id, messages.reply("stop_confirm", lineman["language"]), YES_NO_KEYBOARD)


def _handle_stop_answer(chat_id: int, yes: bool) -> None:
    asked = _pending_stop.pop(chat_id, None)
    lineman = _lineman_by_chat(chat_id)
    if not lineman:
        return
    if not yes or asked is None or time.time() - asked > STOP_CONFIRM_SECONDS:
        send_message(chat_id, messages.reply("stop_cancelled", lineman["language"]), REMOVE_KEYBOARD)
        return
    unlink_lineman(lineman["id"], by="lineman")
    send_message(chat_id, messages.reply("unlinked", lineman["language"]), REMOVE_KEYBOARD)


def _handle_update(upd: dict) -> None:
    msg = upd.get("message") or upd.get("edited_message")
    if not msg or "chat" not in msg:
        return
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    first_name = msg.get("from", {}).get("first_name", "")

    if text.startswith("/start"):
        parts = text.split(maxsplit=1)
        _handle_start(chat_id, first_name, parts[1].strip() if len(parts) > 1 else "")
    elif text.split(maxsplit=1)[:1] in (["/stop"], ["/leave"], ["/unlink"]):
        _handle_stop(chat_id)
    elif chat_id in _pending_stop and text.lower() in YES_WORDS | NO_WORDS:
        _handle_stop_answer(chat_id, text.lower() in YES_WORDS)
    elif msg.get("photo") or (msg.get("document", {}).get("mime_type", "").startswith("image/")):
        _handle_photo(chat_id, msg)
    else:
        lm = _lineman_by_chat(chat_id)
        if lm:
            send_message(chat_id, messages.reply("send_photo", lm["language"]))
        else:
            send_message(chat_id, "Namaskar! Please press Start (/start) to link your account.")


def _poll_loop() -> None:
    me = _call("getMe")
    if me:
        state["bot_username"] = me.get("username")
        log.info("Telegram bot @%s connected", state["bot_username"])
    _call("deleteWebhook")  # getUpdates does not work while a webhook is set
    offset = None
    state["running"] = True
    backoff = 2
    while not _stop.is_set():
        params = {"timeout": 25, "allowed_updates": ["message", "edited_message"]}
        if offset is not None:
            params["offset"] = offset
        try:
            updates = _call("getUpdates", http_timeout=35, **params)
        except Exception as e:  # never let the polling thread die silently
            log.exception("Telegram polling error")
            state["last_error"] = f"getUpdates: {type(e).__name__}"
            updates = None
        if updates is None:
            _stop.wait(backoff)
            backoff = min(backoff * 2, 30)
            continue
        backoff = 2
        state["last_error"] = None
        for upd in updates:
            offset = upd["update_id"] + 1
            try:
                _handle_update(upd)
            except Exception:
                log.exception("Error handling Telegram update")
    state["running"] = False


def start() -> None:
    if not state["enabled"]:
        log.warning("TELEGRAM_BOT_TOKEN not set: Telegram bot disabled (use simulate-photo in the UI).")
        return
    threading.Thread(target=_poll_loop, name="telegram", daemon=True).start()


def stop() -> None:
    _stop.set()
