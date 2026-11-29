"""Seed data: 50 distribution transformers across Bhubaneswar / Khordha and 3 linemen.

`BASELINES` doubles as the "healthy" operating point the simulator drifts around
and the values POST /reset returns a transformer to. Each transformer gets its own
slightly different normal load and oil temperature, so the fleet looks realistic.
Problems are not hard-coded to any one place: the simulator raises random
"stress" episodes on random transformers (see simulator.py).

Coordinates are approximate locality centres, for map links only.
"""
import random

from . import database as db

# Rated LV current at 433 V ~= kVA * 1.333 A. Normal load is 50-78 % of rated.
TRANSFORMERS = [
    # id,      name,                       locality,            kVA, consumers, lat,     lng,     agri feeder
    # --- Khordha district (original set)
    ("TX-482", "Khordha Town DT-482",       "Khordha",           250, 520, 20.1820, 85.6160, 0),
    ("TX-107", "Balianta DT-107",           "Balianta",          100, 310, 20.2480, 85.9030, 1),
    ("TX-330", "Pipili DT-330",             "Pipili",            160, 405, 20.1150, 85.8320, 1),
    ("TX-215", "Jatni Market DT-215",       "Jatni",             250, 610, 20.1600, 85.7070, 0),
    ("TX-091", "Tangi DT-091",              "Tangi",              63, 140, 19.9270, 85.3930, 1),
    ("TX-276", "Begunia DT-276",            "Begunia",           100, 260, 20.1890, 85.4870, 1),
    ("TX-358", "Bolagarh DT-358",           "Bolagarh",           63, 175, 20.1750, 85.3390, 1),
    ("TX-144", "Chandaka DT-144",           "Chandaka",          160, 380, 20.3500, 85.7600, 0),
    # --- Bhubaneswar city
    ("TX-501", "Saheed Nagar DT-501",       "Saheed Nagar",      315, 780, 20.2900, 85.8450, 0),
    ("TX-502", "Patia DT-502",              "Patia",             400, 920, 20.3530, 85.8190, 0),
    ("TX-503", "Chandrasekharpur DT-503",   "Chandrasekharpur",  315, 740, 20.3250, 85.8180, 0),
    ("TX-504", "Nayapalli DT-504",          "Nayapalli",         250, 640, 20.2920, 85.8100, 0),
    ("TX-505", "Old Town DT-505",           "Old Town",          160, 470, 20.2380, 85.8350, 0),
    ("TX-506", "Rasulgarh DT-506",          "Rasulgarh",         250, 600, 20.2930, 85.8620, 0),
    ("TX-507", "Khandagiri DT-507",         "Khandagiri",        250, 580, 20.2560, 85.7800, 0),
    ("TX-508", "Baramunda DT-508",          "Baramunda",         315, 700, 20.2830, 85.7980, 0),
    ("TX-509", "Jaydev Vihar DT-509",       "Jaydev Vihar",      400, 860, 20.3000, 85.8170, 0),
    ("TX-510", "Mancheswar DT-510",         "Mancheswar",        250, 540, 20.3150, 85.8600, 0),
    ("TX-511", "Ashok Nagar DT-511",        "Ashok Nagar",       315, 690, 20.2720, 85.8380, 0),
    ("TX-512", "Ghatikia DT-512",           "Ghatikia",          160, 420, 20.2650, 85.7740, 0),
    ("TX-513", "Sundarpada DT-513",         "Sundarpada",        160, 450, 20.2300, 85.7900, 0),
    ("TX-514", "Tamando DT-514",            "Tamando",           100, 290, 20.2280, 85.7250, 1),
    ("TX-515", "Dumduma DT-515",            "Dumduma",           250, 620, 20.2450, 85.7840, 0),
    ("TX-516", "Pokhariput DT-516",         "Pokhariput",        160, 430, 20.2560, 85.8000, 0),
    ("TX-517", "Laxmisagar DT-517",         "Laxmisagar",        250, 590, 20.2620, 85.8550, 0),
    ("TX-518", "Bomikhal DT-518",           "Bomikhal",          160, 400, 20.2870, 85.8530, 0),
    ("TX-519", "Palasuni DT-519",           "Palasuni",          160, 380, 20.3030, 85.8730, 0),
    ("TX-520", "VSS Nagar DT-520",          "VSS Nagar",         250, 560, 20.3000, 85.8380, 0),
    ("TX-521", "Acharya Vihar DT-521",      "Acharya Vihar",     315, 720, 20.2980, 85.8300, 0),
    ("TX-522", "IRC Village DT-522",        "IRC Village",       250, 610, 20.2970, 85.8210, 0),
    ("TX-523", "Bapuji Nagar DT-523",       "Bapuji Nagar",      250, 570, 20.2650, 85.8380, 0),
    ("TX-524", "Kharavela Nagar DT-524",    "Kharavela Nagar",   315, 660, 20.2710, 85.8420, 0),
    ("TX-525", "Sailashree Vihar DT-525",   "Sailashree Vihar",  250, 590, 20.3330, 85.8150, 0),
    ("TX-526", "Infocity DT-526",           "Infocity",          400, 640, 20.3380, 85.8060, 0),
    ("TX-527", "Nandankanan Road DT-527",   "Nandankanan",       160, 360, 20.3960, 85.8230, 1),
    ("TX-528", "Uttara DT-528",             "Uttara",            100, 280, 20.2120, 85.8550, 1),
    ("TX-529", "Lingipur DT-529",           "Lingipur",          160, 390, 20.2180, 85.8320, 1),
    ("TX-530", "Gothapatna DT-530",         "Gothapatna",        100, 260, 20.2860, 85.7620, 1),
    ("TX-531", "Andharua DT-531",           "Andharua",          100, 240, 20.3230, 85.7650, 1),
    ("TX-532", "Damana DT-532",             "Damana",            250, 560, 20.3380, 85.8250, 0),
    ("TX-533", "Raghunathpur DT-533",       "Raghunathpur",      160, 370, 20.3480, 85.8100, 1),
    ("TX-534", "Kalpana Square DT-534",     "Kalpana Square",    315, 760, 20.2600, 85.8450, 0),
    ("TX-535", "Sampur DT-535",             "Sampur",            160, 410, 20.2600, 85.8620, 0),
    ("TX-536", "Jharpada DT-536",           "Jharpada",          250, 600, 20.2770, 85.8600, 0),
    ("TX-537", "Satya Nagar DT-537",        "Satya Nagar",       250, 580, 20.2840, 85.8400, 0),
    ("TX-538", "Bhimatangi DT-538",         "Bhimatangi",        160, 440, 20.2500, 85.8150, 0),
    ("TX-539", "Chintamaniswar DT-539",     "Chintamaniswar",    160, 420, 20.2620, 85.8500, 0),
    ("TX-540", "Aiginia DT-540",            "Aiginia",           160, 400, 20.2480, 85.7980, 0),
    ("TX-541", "Jagamara DT-541",           "Jagamara",          100, 300, 20.2550, 85.7700, 1),
    ("TX-542", "Siripur DT-542",            "Siripur",           250, 620, 20.2830, 85.8080, 0),
]

LINEMEN = [
    # id, name,             phone,         language, base village, lat,     lng
    (1, "Ramesh Behera",   "+91-90000-00001", "odia",  "Khordha",  20.1820, 85.6160),
    (2, "Sanjay Kumar",    "+91-90000-00002", "hindi", "Jatni",    20.1600, 85.7070),
    (3, "Pradeep Mohanty", "+91-90000-00003", "odia",  "Pipili",   20.1150, 85.8320),
]


def baseline(tx_id: str, capacity_kva: int) -> dict:
    """Healthy operating point, slightly different per transformer (stable: seeded by its id)."""
    rnd = random.Random(tx_id)
    rated = capacity_kva * 1.333
    return {
        "oil_temp": round(rnd.uniform(52.0, 64.0), 1),
        "load_current": round(rated * rnd.uniform(0.50, 0.78), 1),
        "h2": round(rnd.uniform(25.0, 55.0), 1), "ch4": round(rnd.uniform(12.0, 26.0), 1),
        "c2h4": round(rnd.uniform(6.0, 14.0), 1), "c2h2": round(rnd.uniform(0.2, 0.7), 2),
        "moisture_ppm": round(rnd.uniform(9.0, 15.0), 1), "pd_level": round(rnd.uniform(30.0, 70.0), 1),
    }


BASELINES = {t[0]: baseline(t[0], t[3]) for t in TRANSFORMERS}


def seed_if_empty() -> None:
    """Insert any transformer or lineman that is missing. Existing rows (and their history) are left alone,
    so an existing database simply gains the new transformers."""
    have = {r["id"] for r in db.query_all("SELECT id FROM transformers")}
    for tid, name, village, kva, cons, lat, lng, agri in TRANSFORMERS:
        if tid in have:
            continue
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
