"""Seed data: 8 distribution transformers around Bhubaneswar / Khordha and 3 linemen.

`BASELINES` doubles as the "healthy" operating point the simulator drifts around
and the values POST /reset returns a transformer to.
"""
from . import database as db

# Rated LV current at 433 V ~= kVA * 1.333 A. Normal load is 55-75 % of rated.
TRANSFORMERS = [
    # id,      name,                 village,    kVA, consumers, lat,     lng,     agri feeder
    ("TX-482", "Khordha Town DT-482", "Khordha",  250, 520, 20.1820, 85.6160, 0),
    ("TX-107", "Balianta DT-107",     "Balianta", 100, 310, 20.2480, 85.9030, 1),
    ("TX-330", "Pipili DT-330",       "Pipili",   160, 405, 20.1150, 85.8320, 1),
    ("TX-215", "Jatni Market DT-215", "Jatni",    250, 610, 20.1600, 85.7070, 0),
    ("TX-091", "Tangi DT-091",        "Tangi",     63, 140, 19.9270, 85.3930, 1),
    ("TX-276", "Begunia DT-276",      "Begunia",  100, 260, 20.1890, 85.4870, 1),
    ("TX-358", "Bolagarh DT-358",     "Bolagarh",  63, 175, 20.1750, 85.3390, 1),
    ("TX-144", "Chandaka DT-144",     "Chandaka", 160, 380, 20.3500, 85.7600, 0),
]

LINEMEN = [
    # id, name,             phone,         language, base village, lat,     lng
    (1, "Ramesh Behera",   "+91-90000-00001", "odia",  "Khordha",  20.1820, 85.6160),
    (2, "Sanjay Kumar",    "+91-90000-00002", "hindi", "Jatni",    20.1600, 85.7070),
    (3, "Pradeep Mohanty", "+91-90000-00003", "odia",  "Pipili",   20.1150, 85.8320),
]


def baseline(capacity_kva: int) -> dict:
    rated = capacity_kva * 1.333
    return {
        "oil_temp": 58.0, "load_current": round(rated * 0.65, 1),
        "h2": 35.0, "ch4": 18.0, "c2h4": 9.0, "c2h2": 0.4,
        "moisture_ppm": 12.0, "pd_level": 45.0,
    }


BASELINES = {t[0]: baseline(t[3]) for t in TRANSFORMERS}
# A little realism: Jatni market DT runs hot and near full load (shows as "Watch").
BASELINES["TX-215"].update(oil_temp=80.0, load_current=round(250 * 1.333 * 1.02, 1))
BASELINES["TX-091"].update(h2=85.0, moisture_ppm=17.0)


def seed_if_empty() -> None:
    if db.query_one("SELECT COUNT(*) AS n FROM transformers")["n"] == 0:
        for tid, name, village, kva, cons, lat, lng, agri in TRANSFORMERS:
            b = BASELINES[tid]
            db.execute(
                "INSERT INTO transformers (id, name, village, capacity_kva, consumers_served, lat, lng, agri_feeder,"
                " oil_temp, load_current, h2, ch4, c2h4, c2h2, moisture_ppm, pd_level, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, name, village, kva, cons, lat, lng, agri, b["oil_temp"], b["load_current"], b["h2"], b["ch4"],
                 b["c2h4"], b["c2h2"], b["moisture_ppm"], b["pd_level"], db.now_iso()))
    if db.query_one("SELECT COUNT(*) AS n FROM linemen")["n"] == 0:
        for lid, name, phone, lang, village, lat, lng in LINEMEN:
            db.execute("INSERT INTO linemen (id, name, phone, language, base_village, base_lat, base_lng)"
                       " VALUES (?,?,?,?,?,?,?)", (lid, name, phone, lang, village, lat, lng))
