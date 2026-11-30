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

from . import database as db, messages, tts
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


def send_voice(chat_id: int | None, audio: bytes, fmt: str) -> bool:
    """Upload a voice note (OGG/Opus or MP3); Telegram shows it as a playable voice message."""
    if not chat_id or not state["enabled"]:
        return False
    name, mime = ("voice.ogg", "audio/ogg") if fmt == "ogg" else ("voice.mp3", "audio/mpeg")
    try:
        r = requests.post(f"{API}/sendVoice", data={"chat_id": chat_id}, files={"voice": (name, audio, mime)}, timeout=30)
        data = r.json()
        if not data.get("ok"):
            log.warning("Telegram sendVoice failed: %s", data.get("description"))
            return False
        return True
    except (requests.RequestException, ValueError) as e:
        log.warning("Telegram sendVoice error: %s", type(e).__name__)
        return False


def send_voice_later(chat_id: int | None, text: str, language: str | None) -> None:
    """Speak `text` in the lineman's language and send it right after the text message.
    Runs in a background thread so the bot never waits on speech synthesis."""
    code = messages.LANG_CODE.get(language or "", "en")
    if not chat_id or not tts.available(code):
        return

    def work():
        audio = tts.speak(text, code)
        if audio:
            send_voice(chat_id, *audio)
    threading.Thread(target=work, name="voice", daemon=True).start()


def say(chat_id: int | None, key: str, language: str | None, reply_markup: dict | None = None, **kw) -> bool:
    """Send a bot reply as text and as a voice message, in the lineman's chosen language."""
    text = messages.reply(key, language, **kw)
    ok = send_message(chat_id, text, reply_markup)
    if ok:
        send_voice_later(chat_id, text, language)
    return ok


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
            say(chat_id, "removed_by_supervisor", messages.lang_of(lm), REMOVE_KEYBOARD)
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
    # Ask which language he wants; the welcome and any waiting work orders follow his choice.
    send_message(chat_id, messages.CHOOSE_LANGUAGE, messages.LANG_KEYBOARD)


def _set_language(chat_id: int, code: str) -> None:
    """He tapped ଓଡ଼ିଆ / हिन्दी / English: save it, welcome him in it, deliver waiting work."""
    lineman = _lineman_by_chat(chat_id)
    if not lineman:
        send_message(chat_id, "Please press Start (/start) first so I know who you are.", REMOVE_KEYBOARD)
        return
    name = messages.CODE_NAME[code]
    db.update_row("linemen", "id", lineman["id"], {"chat_lang": code})
    # open work orders switch language too, so the next message and voice match his choice
    db.execute("UPDATE tickets SET language = ? WHERE lineman_id = ? AND status != 'closed'", (name, lineman["id"]))
    db.execute("INSERT INTO agent_log (agent, message, created_at) VALUES (?,?,?)",
               ("Telegram", f"{lineman['name']} chose {name.title()} for messages and voice.", db.now_iso()))
    say(chat_id, "welcome", name, REMOVE_KEYBOARD, name=lineman["name"].split()[0])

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
        say(chat_id, "no_ticket", messages.lang_of(lineman))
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
    say(chat_id, "photo_received", messages.lang_of(lineman))


def _handle_stop(chat_id: int) -> None:
    """/stop: ask the lineman to confirm before unlinking (a mis-tap must not cut him off)."""
    lineman = _lineman_by_chat(chat_id)
    if not lineman:
        send_message(chat_id, "This phone is not linked to any lineman. Press /start to link it.", REMOVE_KEYBOARD)
        return
    _pending_stop[chat_id] = time.time()
    say(chat_id, "stop_confirm", messages.lang_of(lineman), YES_NO_KEYBOARD)


def _handle_stop_answer(chat_id: int, yes: bool) -> None:
    asked = _pending_stop.pop(chat_id, None)
    lineman = _lineman_by_chat(chat_id)
    if not lineman:
        return
    if not yes or asked is None or time.time() - asked > STOP_CONFIRM_SECONDS:
        say(chat_id, "stop_cancelled", messages.lang_of(lineman), REMOVE_KEYBOARD)
        return
    unlink_lineman(lineman["id"], by="lineman")
    say(chat_id, "unlinked", messages.lang_of(lineman), REMOVE_KEYBOARD)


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
    elif text.split(maxsplit=1)[:1] == ["/language"]:
        send_message(chat_id, messages.CHOOSE_LANGUAGE, messages.LANG_KEYBOARD)
    elif text in messages.LANG_BUTTONS:
        _set_language(chat_id, messages.LANG_BUTTONS[text])
    elif chat_id in _pending_stop and text.lower() in YES_WORDS | NO_WORDS:
        _handle_stop_answer(chat_id, text.lower() in YES_WORDS)
    elif msg.get("photo") or (msg.get("document", {}).get("mime_type", "").startswith("image/")):
        _handle_photo(chat_id, msg)
    else:
        lm = _lineman_by_chat(chat_id)
        if lm:
            say(chat_id, "send_photo", messages.lang_of(lm))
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
