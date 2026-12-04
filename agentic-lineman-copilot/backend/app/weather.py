"""Weather Agent: live severe-weather watch for every transformer.

Every WEATHER_INTERVAL_MINUTES the app fetches the next WEATHER_HOURS hours of forecast from
Open-Meteo (free, no API key, https://open-meteo.com) in one request for the whole fleet.
Transformers are grouped into ~11 km forecast cells (0.1 degree, about the model's own resolution),
so 50 transformers cost ~11 locations of the free quota instead of 50. If Open-Meteo is busy or
rate-limited (Render's free servers share their IP with many apps), it retries once and then falls
back to MET Norway (api.met.no, free, no key; it has no gusts for India, so gusts are estimated as
1.4 x the sustained wind, a usual gust factor over land).
It looks for weather that can damage a distribution transformer:

    Cyclone     wind gusts >= 89 km/h         (IMD "severe cyclonic storm" wind speeds)
    Storm       wind gusts >= 62 km/h, or a thunderstorm forecast (WMO codes 95, 96, 99)
    Heavy rain  >= 15 mm in one hour, or >= 64.5 mm in 24 hours (IMD "heavy rain")
    Strong wind gusts >= 45 km/h                    -> advisory, shown on the website only

For "warning" and "severe" alerts the linemen based near the affected transformers get a
Telegram warning (text + voice, in their language) listing their transformers and what to
check. The same alert is not sent to the same lineman again within RESEND_HOURS unless it
gets worse.

A test alert (POST /api/weather/test) puts a fake cyclone on the forecast for the demo. It is
clearly marked TEST in the website and in the Telegram message.
"""
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

import requests

from . import agents, database as db, messages, telegram_bot
from .config import WEATHER_ALERTS, WEATHER_HOURS, WEATHER_INTERVAL_MINUTES

log = logging.getLogger("weather")

API_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE = "Open-Meteo live forecast"
SOURCE_URL = "https://open-meteo.com"
MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
MET_SOURCE = "MET Norway live forecast (backup)"
MET_SOURCE_URL = "https://api.met.no"
USER_AGENT = "bidyut-rakshak/1.0 (transformer weather watch)"   # MET Norway asks every app to identify itself
GUST_FACTOR = 1.4
CELL_DEG = 0.1           # forecast cell size (~11 km)
MIN_FETCH_SECONDS = 60   # "Check now" never fetches more than once a minute
NEARBY_KM = 30           # linemen based within this distance of a transformer are warned
RESEND_HOURS = 6
IST = timezone(timedelta(hours=5, minutes=30))

# Current weather across Khordha district, shown on the dashboard.
DISTRICT = "Khordha district"
DISTRICT_PLACES = [
    ("Bhubaneswar", 20.296, 85.825),
    ("Khordha (HQ)", 20.182, 85.616),
    ("Jatni", 20.160, 85.707),
    ("Tangi", 19.927, 85.393),
    ("Balugaon (Chilika)", 19.735, 85.217),
]
# WMO weather codes (Open-Meteo) -> text
WMO_TEXT = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
            51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
            80: "Rain showers", 81: "Rain showers", 82: "Violent rain showers", 95: "Thunderstorm",
            96: "Thunderstorm with hail", 99: "Thunderstorm with hail"}

SEVERITY_RANK = {"advisory": 1, "warning": 2, "severe": 3}
THUNDER_CODES = {95, 96, 99}

# What the lineman should do, per hazard (short, practical).
HAZARD_TEXT = {
    "cyclone": {
        "en": ("Cyclone-force winds", "Check earthing, tighten loose connections, clear trees near the lines, keep spares and the oil kit ready. Do not climb poles during the storm."),
        "hi": ("चक्रवात जैसी तेज़ हवा", "अर्थिंग जाँचें, ढीले कनेक्शन कसें, लाइनों के पास पेड़ हटाएँ, स्पेयर और तेल किट तैयार रखें। तूफ़ान के दौरान खंभे पर न चढ़ें।"),
        "or": ("ବାତ୍ୟା ଭଳି ପ୍ରବଳ ପବନ", "ଆର୍ଥିଂ ଯାଞ୍ଚ କରନ୍ତୁ, ଢିଲା ସଂଯୋଗ ଟାଇଟ କରନ୍ତୁ, ଲାଇନ ପାଖ ଗଛ କାଟନ୍ତୁ, ସ୍ପେୟାର ଓ ତେଲ କିଟ୍ ପ୍ରସ୍ତୁତ ରଖନ୍ତୁ। ଝଡ଼ ସମୟରେ ଖୁଣ୍ଟରେ ଚଢ଼ନ୍ତୁ ନାହିଁ।"),
    },
    "storm": {
        "en": ("Thunderstorm / strong winds", "Check lightning arresters and earthing, and look for loose or hanging lines. Stay off poles while there is lightning."),
        "hi": ("आंधी-तूफ़ान / तेज़ हवा", "लाइटनिंग अरेस्टर और अर्थिंग जाँचें, ढीली या लटकती लाइनें देखें। बिजली चमकने के दौरान खंभे पर न चढ़ें।"),
        "or": ("ବଜ୍ରପାତ ସହ ଝଡ଼ / ପ୍ରବଳ ପବନ", "ଲାଇଟନିଂ ଆରେଷ୍ଟର ଓ ଆର୍ଥିଂ ଯାଞ୍ଚ କରନ୍ତୁ, ଢିଲା କିମ୍ବା ଝୁଲୁଥିବା ତାର ଦେଖନ୍ତୁ। ବିଜୁଳି ଚମକୁଥିବା ବେଳେ ଖୁଣ୍ଟରେ ଚଢ଼ନ୍ତୁ ନାହିଁ।"),
    },
    "heavy_rain": {
        "en": ("Heavy rain / flooding", "Check the plinth for water logging, the breather silica gel and tank seals for water entry. Switch off a transformer if water reaches it."),
        "hi": ("भारी बारिश / जलभराव", "चबूतरे पर जलभराव, ब्रीदर की सिलिका जेल और टैंक सील में पानी जाने की जाँच करें। पानी ट्रांसफॉर्मर तक पहुँचे तो उसे बंद करें।"),
        "or": ("ପ୍ରବଳ ବର୍ଷା / ଜଳଜମା", "ପ୍ଲିନ୍ଥରେ ଜଳଜମା, ବ୍ରିଦରର ସିଲିକା ଜେଲ୍ ଓ ଟାଙ୍କି ସିଲରେ ପାଣି ପଶୁଛି କି ଯାଞ୍ଚ କରନ୍ତୁ। ପାଣି ଟ୍ରାନ୍ସଫର୍ମର ପାଖେ ପହଞ୍ଚିଲେ ସେଟିକୁ ବନ୍ଦ କରନ୍ତୁ।"),
    },
    "wind": {
        "en": ("Strong wind gusts", "Keep an eye on lines near trees."),
        "hi": ("तेज़ हवा के झोंके", "पेड़ों के पास की लाइनों पर नज़र रखें।"),
        "or": ("ପ୍ରବଳ ପବନ", "ଗଛ ପାଖ ଲାଇନ ଉପରେ ନଜର ରଖନ୍ତୁ।"),
    },
}
WARNING_HEAD = {
    "en": "⚠️ WEATHER WARNING: {hazard} expected around {when}.",
    "hi": "⚠️ मौसम चेतावनी: {when} के आसपास {hazard} की संभावना।",
    "or": "⚠️ ପାଣିପାଗ ଚେତାବନୀ: {when} ବେଳକୁ {hazard} ର ସମ୍ଭାବନା।",
}
WARNING_TX = {"en": "Your transformers at risk:", "hi": "खतरे वाले आपके ट्रांसफॉर्मर:", "or": "ବିପଦରେ ଥିବା ଆପଣଙ୍କ ଟ୍ରାନ୍ସଫର୍ମର:"}
WARNING_DETAIL = {"en": "Forecast: gusts up to {gust} km/h, rain up to {rain} mm in 24 h.",
                  "hi": "पूर्वानुमान: हवा के झोंके {gust} किमी/घंटा तक, 24 घंटे में {rain} मिमी तक बारिश।",
                  "or": "ପୂର୍ବାନୁମାନ: ପବନ {gust} କିମି/ଘଣ୍ଟା ପର୍ଯ୍ୟନ୍ତ, 24 ଘଣ୍ଟାରେ {rain} ମିମି ପର୍ଯ୍ୟନ୍ତ ବର୍ଷା।"}
MORE = {"en": "more (see the website)", "hi": "और (वेबसाइट पर देखें)", "or": "ଅଧିକ (ୱେବସାଇଟରେ ଦେଖନ୍ତୁ)"}
TEST_PREFIX = {"en": "[TEST ALERT, not real] ", "hi": "[परीक्षण, असली नहीं] ", "or": "[ପରୀକ୍ଷା, ପ୍ରକୃତ ନୁହେଁ] "}

state = {
    "enabled": WEATHER_ALERTS,
    "source": SOURCE, "source_url": SOURCE_URL,
    "checked_at": None,          # last successful forecast fetch (UTC ISO)
    "error": None,
    "alerts": [],                # current alerts, worst first
    "conditions": {},            # tx_id -> {"gust_now", "rain_24h", "max_gust", ...}
    "test": None,                # {"kind", "until"} while a demo alert is active
    "district": None,            # current weather across Khordha district
}
_last_fetch = 0.0
_sent: dict[tuple[int, str], tuple[float, int]] = {}   # (lineman_id, hazard) -> (time sent, severity rank)
_stop = threading.Event()
_wake = threading.Event()
_lock = threading.Lock()


# ------------------------------------------------------------------ forecast
class WeatherError(Exception):
    pass


def _cells(txs: list[dict]) -> dict[tuple, dict]:
    """Group transformers into ~11 km cells: cell key -> {"lat", "lng", "ids"}."""
    cells: dict[tuple, dict] = {}
    for t in txs:
        key = (round(t["lat"] / CELL_DEG), round(t["lng"] / CELL_DEG))
        c = cells.setdefault(key, {"lats": [], "lngs": [], "ids": []})
        c["lats"].append(t["lat"]); c["lngs"].append(t["lng"]); c["ids"].append(t["id"])
    for c in cells.values():
        c["lat"] = sum(c.pop("lats")) / len(c["ids"])
        c["lng"] = sum(c.pop("lngs")) / len(c["ids"])
    return cells


def _get(url: str, params: dict, label: str) -> requests.Response:
    """GET with one retry when the service is busy or rate-limited."""
    for attempt in (1, 2):
        try:
            r = requests.get(url, params=params, timeout=20, headers={"User-Agent": USER_AGENT})
        except requests.RequestException as e:
            if attempt == 2:
                raise WeatherError(f"{label}: {type(e).__name__}") from e
            time.sleep(3)
            continue
        if r.ok:
            return r
        try:
            reason = r.json().get("reason") or r.reason
        except ValueError:
            reason = r.reason
        if attempt == 2 or (r.status_code != 429 and r.status_code < 500):
            raise WeatherError(f"{label} {r.status_code}: {reason}")
        time.sleep(3)
    raise WeatherError(f"{label}: no response")


def _fetch_open_meteo(cells: list[dict]) -> list[dict]:
    params = {
        "latitude": ",".join(f"{c['lat']:.3f}" for c in cells),
        "longitude": ",".join(f"{c['lng']:.3f}" for c in cells),
        "hourly": "wind_gusts_10m,precipitation,weather_code",
        "forecast_hours": WEATHER_HOURS, "timezone": "Asia/Kolkata", "wind_speed_unit": "kmh",
    }
    data = _get(API_URL, params, "Open-Meteo").json()
    data = data if isinstance(data, list) else [data]
    return [d.get("hourly") or {} for d in data]


def _fetch_met_no(cells: list[dict]) -> list[dict]:
    """Same hourly shape as Open-Meteo, from MET Norway (one request per cell)."""
    out = []
    for c in cells:
        series = _get(MET_URL, {"lat": f"{c['lat']:.3f}", "lon": f"{c['lng']:.3f}"}, "MET Norway").json()
        h = {"time": [], "wind_gusts_10m": [], "precipitation": [], "weather_code": []}
        for step in series["properties"]["timeseries"]:
            nxt = step["data"].get("next_1_hours")
            if not nxt:            # hourly steps only (later ones are 6-hourly)
                break
            t = datetime.fromisoformat(step["time"].replace("Z", "+00:00")).astimezone(IST)
            h["time"].append(t.strftime("%Y-%m-%dT%H:%M"))
            h["wind_gusts_10m"].append(round(step["data"]["instant"]["details"].get("wind_speed", 0) * 3.6 * GUST_FACTOR, 1))
            h["precipitation"].append(nxt.get("details", {}).get("precipitation_amount", 0))
            h["weather_code"].append(95 if "thunder" in nxt.get("summary", {}).get("symbol_code", "") else 0)
            if len(h["time"]) >= WEATHER_HOURS:
                break
        out.append(h)
    return out


def _met_text(symbol: str) -> str:
    """MET Norway symbol code (e.g. 'lightrainshowers_day') -> text."""
    base = symbol.split("_")[0]
    for key, text in (("thunder", "Thunderstorm"), ("heavyrain", "Heavy rain"), ("lightrain", "Light rain"),
                      ("rain", "Rain"), ("sleet", "Sleet"), ("fog", "Fog"), ("partlycloudy", "Partly cloudy"),
                      ("cloudy", "Cloudy"), ("fair", "Mainly clear"), ("clearsky", "Clear sky")):
        if key in base:
            return text
    return base or "–"


def _district_open_meteo() -> list[dict]:
    params = {
        "latitude": ",".join(str(p[1]) for p in DISTRICT_PLACES),
        "longitude": ",".join(str(p[2]) for p in DISTRICT_PLACES),
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,"
                   "precipitation,weather_code,is_day",
        "timezone": "Asia/Kolkata", "wind_speed_unit": "kmh",
    }
    data = _get(API_URL, params, "Open-Meteo").json()
    data = data if isinstance(data, list) else [data]
    out = []
    for (name, lat, lng), d in zip(DISTRICT_PLACES, data):
        c = d["current"]
        code = c.get("weather_code") or 0
        out.append({"name": name, "temp": c.get("temperature_2m"), "feels": c.get("apparent_temperature"),
                    "humidity": c.get("relative_humidity_2m"), "wind": c.get("wind_speed_10m"),
                    "gust": c.get("wind_gusts_10m"), "rain": c.get("precipitation"),
                    "condition": WMO_TEXT.get(code, "–"), "code": code, "day": bool(c.get("is_day", 1))})
    return out


def _district_met_no() -> list[dict]:
    out = []
    for name, lat, lng in DISTRICT_PLACES:
        step = _get(MET_URL, {"lat": f"{lat:.3f}", "lon": f"{lng:.3f}"}, "MET Norway").json()["properties"]["timeseries"][0]
        now = step["data"]["instant"]["details"]
        nxt = step["data"].get("next_1_hours") or {}
        symbol = nxt.get("summary", {}).get("symbol_code", "")
        wind = round(now.get("wind_speed", 0) * 3.6, 1)
        out.append({"name": name, "temp": now.get("air_temperature"), "feels": None,
                    "humidity": now.get("relative_humidity"), "wind": wind, "gust": round(wind * GUST_FACTOR, 1),
                    "rain": nxt.get("details", {}).get("precipitation_amount"),
                    "condition": _met_text(symbol), "code": 95 if "thunder" in symbol else None,
                    "day": not symbol.endswith("_night")})
    return out


def _district() -> dict | None:
    """Current weather at the main places of Khordha district (Open-Meteo, else MET Norway)."""
    for fetch, source, url in ((_district_open_meteo, SOURCE, SOURCE_URL), (_district_met_no, MET_SOURCE, MET_SOURCE_URL)):
        try:
            return {"name": DISTRICT, "places": fetch(), "source": source, "source_url": url,
                    "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        except (WeatherError, ValueError, KeyError, IndexError) as e:
            log.warning("District weather failed: %s", e)
    return None


def _forecast(txs: list[dict]) -> tuple[dict, str, str]:
    """Hourly forecast per transformer id, from Open-Meteo, else MET Norway."""
    cells = list(_cells(txs).values())
    errors = []
    for fetch, source, url in ((_fetch_open_meteo, SOURCE, SOURCE_URL), (_fetch_met_no, MET_SOURCE, MET_SOURCE_URL)):
        try:
            hourly = fetch(cells)
            return {tid: h for c, h in zip(cells, hourly) for tid in c["ids"]}, source, url
        except (WeatherError, ValueError, KeyError) as e:
            log.warning("Weather fetch failed: %s", e)
            errors.append(str(e))
    raise WeatherError("; ".join(errors))


def _assess(hourly: dict) -> dict:
    """Worst hazard in one location's hourly forecast."""
    times = hourly.get("time") or []
    gusts = [g or 0 for g in hourly.get("wind_gusts_10m") or []]
    rain = [p or 0 for p in hourly.get("precipitation") or []]
    codes = [c or 0 for c in hourly.get("weather_code") or []]
    rain_24h = max((sum(rain[i:i + 24]) for i in range(max(1, len(rain) - 23))), default=0)
    max_gust = max(gusts, default=0)
    max_rain_1h = max(rain, default=0)
    thunder = [i for i, c in enumerate(codes) if c in THUNDER_CODES]

    hazard, severity, peak = None, None, None
    if max_gust >= 89:
        hazard, severity, peak = "cyclone", "severe", gusts.index(max_gust)
    elif max_gust >= 62 or thunder:
        hazard, severity = "storm", "warning"
        peak = gusts.index(max_gust) if max_gust >= 62 else thunder[0]
    elif max_rain_1h >= 15 or rain_24h >= 64.5:
        hazard, severity, peak = "heavy_rain", "warning", rain.index(max_rain_1h)
    elif max_gust >= 45:
        hazard, severity, peak = "wind", "advisory", gusts.index(max_gust)
    return {"hazard": hazard, "severity": severity, "peak_time": times[peak] if peak is not None and times else None,
            "gust_now": gusts[0] if gusts else None, "max_gust": round(max_gust, 1),
            "max_rain_1h": round(max_rain_1h, 1), "rain_24h": round(rain_24h, 1), "thunder": bool(thunder)}


def _test_conditions() -> dict:
    """Demo cyclone: landfall in about 18 hours."""
    peak = (datetime.now(IST) + timedelta(hours=18)).strftime("%Y-%m-%dT%H:00")
    return {"hazard": "cyclone", "severity": "severe", "peak_time": peak, "gust_now": 38.0,
            "max_gust": 118.0, "max_rain_1h": 32.0, "rain_24h": 186.0, "thunder": True}


# ------------------------------------------------------------------ alerts
def _group(txs: list[dict], conditions: dict, test: bool) -> list[dict]:
    """One alert per hazard + severity, listing the transformers it affects."""
    alerts: dict[tuple, dict] = {}
    for t in txs:
        c = conditions.get(t["id"])
        if not c or not c["hazard"]:
            continue
        a = alerts.setdefault((c["hazard"], c["severity"]), {
            "hazard": c["hazard"], "severity": c["severity"], "title": HAZARD_TEXT[c["hazard"]]["en"][0],
            "advice": HAZARD_TEXT[c["hazard"]]["en"][1], "test": test,
            "peak_time": c["peak_time"], "max_gust": 0, "rain_24h": 0, "transformers": [], "notified": []})
        a["transformers"].append({"id": t["id"], "village": t["village"]})
        a["max_gust"] = max(a["max_gust"], c["max_gust"])
        a["rain_24h"] = max(a["rain_24h"], c["rain_24h"])
        if c["peak_time"] and (not a["peak_time"] or c["peak_time"] < a["peak_time"]):
            a["peak_time"] = c["peak_time"]
    return sorted(alerts.values(), key=lambda a: -SEVERITY_RANK[a["severity"]])


def _nearby_linemen(tx: dict, linemen: list[dict]) -> list[dict]:
    """Linemen based within NEARBY_KM of the transformer; if none, the closest one."""
    with_base = [lm for lm in linemen if lm["base_lat"] is not None]
    if not with_base:
        return []
    dist = {lm["id"]: agents.haversine_km(tx["lat"], tx["lng"], lm["base_lat"], lm["base_lng"]) for lm in with_base}
    near = [lm for lm in with_base if dist[lm["id"]] <= NEARBY_KM]
    return near or [min(with_base, key=lambda lm: dist[lm["id"]])]


def _when(peak_time: str | None, code: str) -> str:
    if not peak_time:
        return {"en": "the next 48 hours", "hi": "अगले 48 घंटों", "or": "ଆଗାମୀ 48 ଘଣ୍ଟା"}[code]
    return datetime.fromisoformat(peak_time).strftime("%d %b, %I:%M %p")


def _message(alert: dict, txs: list[dict], code: str) -> str:
    hazard, advice = HAZARD_TEXT[alert["hazard"]][code]
    lines = [(TEST_PREFIX[code] if alert["test"] else "") + WARNING_HEAD[code].format(hazard=hazard, when=_when(alert["peak_time"], code)),
             WARNING_DETAIL[code].format(gust=round(alert["max_gust"]), rain=round(alert["rain_24h"])),
             "", WARNING_TX[code]]
    lines += [f"• {t['id']} {messages.VILLAGE_LOCAL.get(t['village'], {}).get(code, t['village'])}" for t in txs[:10]]
    if len(txs) > 10:
        lines.append(f"+ {len(txs) - 10} {MORE[code]}")
    lines += ["", advice]
    return "\n".join(lines)


def _notify(alert: dict, txs_by_id: dict, linemen: list[dict]) -> None:
    """Warn the linemen near the affected transformers (warning / severe only)."""
    if SEVERITY_RANK[alert["severity"]] < SEVERITY_RANK["warning"]:
        return
    per_lineman: dict[int, list[dict]] = {}
    for t in alert["transformers"]:
        for lm in _nearby_linemen(txs_by_id[t["id"]], linemen):
            per_lineman.setdefault(lm["id"], []).append(t)
    by_id = {lm["id"]: lm for lm in linemen}
    now = time.time()
    rank = SEVERITY_RANK[alert["severity"]]
    for lid, txs in per_lineman.items():
        lm = by_id[lid]
        txs.sort(key=lambda t: agents.haversine_km(txs_by_id[t["id"]]["lat"], txs_by_id[t["id"]]["lng"],
                                                   lm["base_lat"], lm["base_lng"]))   # closest first
        key = (lid, ("test:" if alert["test"] else "") + alert["hazard"])
        last = _sent.get(key)
        already = last and now - last[0] < RESEND_HOURS * 3600 and last[1] >= rank
        entry = {"id": lid, "name": lm["name"], "linked": bool(lm["telegram_chat_id"]),
                 "transformers": [t["id"] for t in txs], "sent": False}
        if already:
            entry["sent"] = True       # warned recently about the same thing
        elif lm["telegram_chat_id"]:
            language = messages.lang_of(lm)
            code = messages.LANG_CODE.get(language, "en")
            text = _message(alert, txs, code)
            if telegram_bot.send_message(lm["telegram_chat_id"], text):
                telegram_bot.send_voice_later(lm["telegram_chat_id"], text, language)
                entry["sent"] = True
                _sent[key] = (now, rank)
                agents.log_step("Weather Agent", f"{'TEST ' if alert['test'] else ''}{alert['title']} warning sent to "
                                f"{lm['name']} for {', '.join(entry['transformers'])}.")
        alert["notified"].append(entry)


def check(force: bool = True) -> dict:
    """Fetch the forecast, update alerts and warn linemen. Safe to call any time.

    force=False (the "Check now" button) skips the fetch if one ran in the last minute."""
    global _last_fetch
    with _lock:
        txs = db.query_all("SELECT id, name, village, lat, lng FROM transformers ORDER BY id")
        if not txs:
            return state
        test = state["test"]
        if test and test["until"] < time.time():
            state["test"] = test = None
        if not force and time.time() - _last_fetch < MIN_FETCH_SECONDS:
            conditions = {k: v for k, v in state["conditions"].items()}
        else:
            _last_fetch = time.time()
            try:
                hourly, source, url = _forecast(txs)
                conditions = {t["id"]: _assess(hourly.get(t["id"]) or {}) for t in txs}
                state.update(checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             error=None, source=source, source_url=url)
            except WeatherError as e:
                state["error"] = f"Weather services unavailable, showing the last forecast ({e})"
                conditions = dict(state["conditions"])
            state["district"] = _district() or state["district"]   # keep the last reading if both services fail
        if test is None:   # a test cyclone left over from the last check -> back to the real forecast
            conditions = {k: (v.get("real") if v.get("is_test") else v) for k, v in conditions.items()}
            conditions = {k: v for k, v in conditions.items() if v}
        if test:   # demo: a cyclone over the whole circle, on top of the real readings
            for t in txs:
                real = conditions.get(t["id"]) or {}
                conditions[t["id"]] = {**_test_conditions(), "is_test": True, "real": real.get("real", real),
                                       "gust_now": (real.get("real", real)).get("gust_now")}
        state["conditions"] = conditions
        alerts = _group(txs, conditions, bool(test))
        linemen = db.query_all("SELECT * FROM linemen")
        txs_by_id = {t["id"]: t for t in txs}
        for a in alerts:
            _notify(a, txs_by_id, linemen)
        if alerts and not state["alerts"]:
            agents.log_step("Weather Agent", f"{alerts[0]['title']} forecast for {len(alerts[0]['transformers'])} transformers.")
        state["alerts"] = alerts
        return state


def start_test(hours: float = 1.0) -> dict:
    state["test"] = {"kind": "cyclone", "until": time.time() + hours * 3600}
    return check()


def stop_test() -> dict:
    state["test"] = None
    for key in [k for k in _sent if k[1].startswith("test:")]:
        _sent.pop(key, None)
    return check()


def for_transformer(tx_id: str) -> dict | None:
    c = state["conditions"].get(tx_id)
    return {**c, "test": bool(state["test"])} if c else None


# ------------------------------------------------------------------ loop
def _loop() -> None:
    log.info("Weather watch started (every %d min, %d h ahead)", WEATHER_INTERVAL_MINUTES, WEATHER_HOURS)
    while not _stop.is_set():
        try:
            check()
        except Exception:   # never let the weather thread die
            log.exception("Weather check failed")
        _wake.wait(WEATHER_INTERVAL_MINUTES * 60)
        _wake.clear()


def start() -> None:
    if WEATHER_ALERTS:
        threading.Thread(target=_loop, name="weather", daemon=True).start()


def stop() -> None:
    _stop.set()
    _wake.set()
