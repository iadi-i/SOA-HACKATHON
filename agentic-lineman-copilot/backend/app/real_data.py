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
fits a Bhubaneswar distribution transformer of that rating.

Gases (H2, CH4, C2H4, C2H2) and moisture replay real online-monitor readings, in ppm as
measured, from the UK power-station DGA dataset:
    Lewis, Wild & Allcock (2022), Zenodo https://zenodo.org/records/5796243, CC BY 4.0
    (data from EDF Energy Nuclear Generation), about one reading per hour.
Only the units that stay within normal limits are used (see scripts/prepare_dga.py), one per
transformer from its own starting point, one real reading per simulator tick.
Partial discharge stays simulated: there is no public time series for it.
"""
import csv
import logging
import random
from pathlib import Path

from .config import BASE_DIR

log = logging.getLogger("real_data")

DATA_FILE = BASE_DIR / "data" / "ett_profiles.csv"
SOURCE_URL = "https://github.com/zhouhaoyi/ETDataset"
DGA_FILE = BASE_DIR / "data" / "dga_profiles.csv"
DGA_URL = "https://zenodo.org/records/5796243"
DGA_SIGNALS = {"h2": "h2", "ch4": "ch4", "c2h4": "c2h4", "c2h2": "c2h2", "moisture_ppm": "water"}
OIL_SCALE = 0.5            # ETT units sit in a colder climate with a wider oil-temperature swing
LOAD_CLIP = (0.35, 1.25)

_dates: list[str] = []
_series: dict[str, tuple[list[float], list[float], float, float]] = {}   # unit -> (load, ot, median load, median ot)
_cursor: dict[str, tuple[str, int]] = {}                                    # tx_id -> (unit, row index)
_dga: dict[str, list[dict]] = {}                                            # UK unit -> readings, oldest first
_dga_cursor: dict[str, tuple[str, int]] = {}                                # tx_id -> (unit, row index)
_dga_tried = False


def _load_dga() -> bool:
    global _dga_tried
    if _dga or _dga_tried:
        return bool(_dga)
    _dga_tried = True
    if not Path(DGA_FILE).exists():
        log.warning("Real gas data file %s missing: gases stay simulated", DGA_FILE)
        return False
    with open(DGA_FILE, newline="") as f:
        for r in csv.DictReader(f):
            _dga.setdefault(r["unit"], []).append(
                {"t": r["timestamp"], **{k: float(r[col]) for k, col in DGA_SIGNALS.items()}})
    log.info("Loaded real gas readings for %d units from %s", len(_dga), DGA_FILE.name)
    return True


def _dga_start(tx_id: str) -> tuple[str, int]:
    if tx_id not in _dga_cursor:
        rnd = random.Random("dga:" + tx_id)
        unit = rnd.choice(sorted(_dga))
        _dga_cursor[tx_id] = (unit, rnd.randrange(len(_dga[unit])))
    return _dga_cursor[tx_id]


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


def signals() -> tuple[str, ...]:
    """Signals that currently come from real data."""
    return (("oil_temp", "load_current") if _load() else ()) + (tuple(DGA_SIGNALS) if _load_dga() else ())


def _start(tx_id: str) -> tuple[str, int]:
    if tx_id not in _cursor:
        rnd = random.Random("ett:" + tx_id)
        _cursor[tx_id] = (rnd.choice(("ETTm1", "ETTm2")), rnd.randrange(len(_dates)))
    return _cursor[tx_id]


def current(tx_id: str, base: dict) -> dict | None:
    """Real-data values for this transformer's current position (does not advance)."""
    out = {}
    if _load():
        unit, i = _start(tx_id)
        load, ot, med_load, med_ot = _series[unit]
        ratio = min(LOAD_CLIP[1], max(LOAD_CLIP[0], load[i] / med_load))
        out.update({"load_current": round(base["load_current"] * ratio, 2),
                    "oil_temp": round(base["oil_temp"] + OIL_SCALE * (ot[i] - med_ot), 2)})
    if _load_dga():
        unit, i = _dga_start(tx_id)
        row = _dga[unit][i]
        out.update({k: row[k] for k in DGA_SIGNALS})
    return out or None


def advance(tx_id: str) -> None:
    if _load():
        unit, i = _start(tx_id)
        _cursor[tx_id] = (unit, (i + 1) % len(_dates))
    if _load_dga():
        unit, i = _dga_start(tx_id)
        _dga_cursor[tx_id] = (unit, (i + 1) % len(_dga[unit]))


def source(tx_id: str) -> list[dict]:
    """What the dashboard shows as the data source of each real signal."""
    out = []
    if _load():
        unit, i = _start(tx_id)
        out.append({"dataset": unit, "timestamp": _dates[i], "url": SOURCE_URL,
                    "signals": ["oil_temp", "load_current"]})
    if _load_dga():
        unit, i = _dga_start(tx_id)
        out.append({"dataset": f"UK {unit}", "timestamp": _dga[unit][i]["t"], "url": DGA_URL,
                    "signals": list(DGA_SIGNALS)})
    return out
