"""Text-to-speech for Telegram voice messages (Odia / Hindi / English).

Providers, best first:
  1. Azure Speech (needs AZURE_SPEECH_KEY): native neural voices for all three languages,
     including Odia (or-IN-SubhasiniNeural). Returns OGG/Opus, Telegram's own voice format.
  2. edge-tts (free, no key): the same Microsoft neural voices for Hindi and Indian English.
     It has no Odia voice, so without Azure, Odia linemen get text only. A Hindi voice
     reading Odia text sounds wrong, so we never fall back to that.
Every failure returns None: the text message is always sent, voice is a bonus.
"""
import asyncio
import html
import logging
import re
import threading
from collections import OrderedDict

import requests

from .config import AZURE_SPEECH_KEY, AZURE_SPEECH_REGION, VOICE_MESSAGES

log = logging.getLogger("tts")

VOICES = {"or": "or-IN-SubhasiniNeural", "hi": "hi-IN-SwaraNeural", "en": "en-IN-NeerjaNeural"}
LOCALES = {"or": "or-IN", "hi": "hi-IN", "en": "en-IN"}
RATE = "-6%"   # a little slower than default: easier to follow in the field

_cache: OrderedDict[tuple[str, str], tuple[bytes, str]] = OrderedDict()
_lock = threading.Lock()
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")
_WO = re.compile(r"WO-\d{8}-0*(\d+)")


def available(code: str) -> bool:
    return VOICE_MESSAGES and (bool(AZURE_SPEECH_KEY) or code in ("hi", "en"))


def spoken(text: str) -> str:
    """Make a message pleasant to hear: no emoji, short work-order numbers, no separators."""
    text = text.split("— English —")[0]
    text = _EMOJI.sub("", text)
    text = _WO.sub(lambda m: m.group(1), text)          # "WO-20261130-0012" -> "12"
    text = re.sub(r"\(P[123]\)", "", text)               # priority tags read badly aloud
    text = re.sub(r"\s*\n+\s*", ". ", text).replace("..", ".")
    return re.sub(r"\s{2,}", " ", text).strip(" .")


def _azure(text: str, code: str) -> tuple[bytes, str] | None:
    ssml = (f"<speak version='1.0' xml:lang='{LOCALES[code]}'><voice name='{VOICES[code]}'>"
            f"<prosody rate='{RATE}'>{html.escape(text)}</prosody></voice></speak>")
    try:
        r = requests.post(f"https://{AZURE_SPEECH_REGION}.tts.speech.microsoft.com/cognitiveservices/v1",
                          data=ssml.encode("utf-8"), timeout=20, headers={
                              "Ocp-Apim-Subscription-Key": AZURE_SPEECH_KEY,
                              "Content-Type": "application/ssml+xml",
                              "X-Microsoft-OutputFormat": "ogg-24khz-16bit-mono-opus",
                              "User-Agent": "bidyut-rakshak"})
        if r.status_code == 200 and r.content:
            return r.content, "ogg"
        log.warning("Azure TTS failed: HTTP %s", r.status_code)
    except requests.RequestException as e:
        log.warning("Azure TTS error: %s", type(e).__name__)
    return None


def _edge(text: str, code: str) -> tuple[bytes, str] | None:
    try:
        import edge_tts
    except ImportError:
        log.warning("edge-tts is not installed; no voice for %s", code)
        return None

    async def run() -> bytes:
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, VOICES[code], rate=RATE).stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
        return bytes(audio)

    try:
        audio = asyncio.run(run())   # called from worker threads, never from the event loop
        return (audio, "mp3") if audio else None
    except Exception as e:   # network / service errors must never break messaging
        log.warning("edge-tts failed for %s: %s", code, type(e).__name__)
        return None


def speak(text: str, code: str) -> tuple[bytes, str] | None:
    """Return (audio bytes, "ogg" | "mp3") for `text` in language `code`, or None."""
    if not available(code) or code not in VOICES:
        return None
    text = spoken(text)
    if not text:
        return None
    key = (code, text)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    result = _azure(text, code) if AZURE_SPEECH_KEY else _edge(text, code)
    if result:
        with _lock:
            _cache[key] = result
            while len(_cache) > 64:
                _cache.popitem(last=False)
    return result
