"""Real load-current and oil-temperature profiles from the public ETT dataset.

Source: ETDataset (Zhou et al., Informer, AAAI 2021), CC BY 4.0
        https://github.com/zhouhaoyi/ETDataset
Two real distribution transformers ("ETTm1", "ETTm2"), one reading every 15 minutes,
2016-07-01 .. 2018-06-26. Prepared into data/ett_profiles.csv by scripts/prepare_ett.py.

Each of our transformers replays one of the two real units, starting at its own point in
the two years (stable per id), and moves forward one real 15-minute reading per simulator
tick. The real values are mapped onto each unit:

    load_current = healthy load * (real load / median real load)      clipped to 0.35-1.25x
    oil_temp     = healthy oil temp + OIL_SCALE * (real OT - median real OT)

so the shape (daily cycle, seasons, real noise, dips and peaks) is real, while the level
fits a Bhubaneswar distribution transformer of that rating. Gases, moisture and partial
discharge stay simulated: there is no public time series for them.
"""
import csv
import logging
import random
from pathlib import Path

from .config import BASE_DIR

log = logging.getLogger("real_data")

DATA_FILE = BASE_DIR / "data" / "ett_profiles.csv"
SOURCE_URL = "https://github.com/zhouhaoyi/ETDataset"
OIL_SCALE = 0.5            # ETT units sit in a colder climate with a wider oil-temperature swing
LOAD_CLIP = (0.35, 1.25)

_dates: list[str] = []
_series: dict[str, tuple[list[float], list[float], float, float]] = {}   # unit -> (load, ot, median load, median ot)
_cursor: dict[str, tuple[str, int]] = {}                                    # tx_id -> (unit, row index)


def _load() -> bool:
    if _dates:
        return True
    if not Path(DATA_FILE).exists():
        log.warning("Real data file %s missing: load/oil temp stay simulated", DATA_FILE)
        return False
    cols = {"ETTm1": ([], []), "ETTm2": ([], [])}
    with open(DATA_FILE, newline="") as f:
        for r in csv.DictReader(f):
            _dates.append(r["date"])
            for unit, key in (("ETTm1", "m1"), ("ETTm2", "m2")):
                cols[unit][0].append(float(r[f"{key}_load"]))
                cols[unit][1].append(float(r[f"{key}_ot"]))
    for unit, (load, ot) in cols.items():
        _series[unit] = (load, ot, sorted(load)[len(load) // 2], sorted(ot)[len(ot) // 2])
    log.info("Loaded %d real readings per unit from %s", len(_dates), DATA_FILE.name)
    return True


def available() -> bool:
    return _load()


def _start(tx_id: str) -> tuple[str, int]:
    if tx_id not in _cursor:
        rnd = random.Random("ett:" + tx_id)
        _cursor[tx_id] = (rnd.choice(("ETTm1", "ETTm2")), rnd.randrange(len(_dates)))
    return _cursor[tx_id]


def current(tx_id: str, base: dict) -> dict | None:
    """Real-data values for this transformer's current position (does not advance)."""
    if not _load():
        return None
    unit, i = _start(tx_id)
    load, ot, med_load, med_ot = _series[unit]
    ratio = min(LOAD_CLIP[1], max(LOAD_CLIP[0], load[i] / med_load))
    return {"load_current": round(base["load_current"] * ratio, 2),
            "oil_temp": round(base["oil_temp"] + OIL_SCALE * (ot[i] - med_ot), 2)}


def advance(tx_id: str) -> None:
    if _load():
        unit, i = _start(tx_id)
        _cursor[tx_id] = (unit, (i + 1) % len(_dates))


def source(tx_id: str) -> dict | None:
    """What the dashboard shows as the data source for load and oil temperature."""
    if not _load():
        return None
    unit, i = _start(tx_id)
    return {"dataset": unit, "timestamp": _dates[i], "url": SOURCE_URL,
            "signals": ["oil_temp", "load_current"]}
