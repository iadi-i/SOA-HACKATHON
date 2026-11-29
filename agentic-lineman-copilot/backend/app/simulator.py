"""Sensor simulator (stands in for the IoT gateway).

Every SIM_INTERVAL_SECONDS each transformer's readings drift a little around a
target. Normally the target is the healthy baseline; when a fault is injected
the target moves to that fault's signature, and readings approach it gradually
(first-order lag), so the risk score climbs over ~10-20 seconds like a real
developing fault.

# REAL-SENSOR PLUG-IN POINT ---------------------------------------------------
# Real devices should call `ingest_reading(tx_id, reading)` (exposed as
# POST /api/transformers/{id}/readings). Call `stop_simulation_for(tx_id)` /
# set SIMULATE=false to hand a transformer over to live data.
# ---------------------------------------------------------------------------
"""
import logging
import random
import threading
import time
from collections import deque

from . import agents, database as db, risk
from .config import RISK_TRIGGER, SIM_INTERVAL_SECONDS
from .seed import BASELINES

log = logging.getLogger("simulator")

SIGNALS = ("oil_temp", "load_current", "h2", "ch4", "c2h4", "c2h2", "moisture_ppm", "pd_level")
VALID_FAULTS = ("overload", "moisture", "partial_discharge", "arcing")

# Multipliers / absolute targets applied on top of the baseline for each injected fault.
FAULT_TARGETS = {
    "overload":          lambda b, kva: {"load_current": risk.rated_current(kva) * 1.45, "oil_temp": 104.0},
    "moisture":          lambda b, kva: {"h2": 420.0, "moisture_ppm": 42.0, "oil_temp": b["oil_temp"] + 4},
    "partial_discharge": lambda b, kva: {"h2": 560.0, "pd_level": 820.0, "ch4": 45.0},
    "arcing":            lambda b, kva: {"c2h2": 32.0, "h2": 280.0, "c2h4": 70.0, "oil_temp": b["oil_temp"] + 8},
}
NOISE = {"oil_temp": 0.4, "load_current": 0.012, "h2": 1.5, "ch4": 0.8, "c2h4": 0.5, "c2h2": 0.05,
         "moisture_ppm": 0.3, "pd_level": 3.0}
APPROACH = 0.22  # fraction of the gap closed per tick

HISTORY: dict[str, deque] = {}       # tx_id -> recent readings for charts
_manual_ids: set[str] = set()        # transformers fed by real data (not simulated)
_stop = threading.Event()

# ---------------------------------------------------------------------------
# Random "stress episodes": every so often a random transformer anywhere in the
# fleet drifts into the Watch band (peak load, hot spell or moisture creeping in)
# for a minute or two, then recovers. The targets are tuned to stay BELOW the
# risk trigger, so these episodes never create tickets or Telegram messages on
# their own; real critical faults still come from inject-fault (or real sensors).
# ---------------------------------------------------------------------------
STRESS: dict[str, dict] = {}         # tx_id -> {"kind", "targets", "until"}
STRESS_START_CHANCE = 0.25           # chance per tick to start a new episode (if below the cap)
STRESS_SECONDS = (40, 150)


def _stress_targets(kind: str, base: dict, kva: float) -> dict:
    rated = risk.rated_current(kva)
    if kind == "peak_load":      # evening / irrigation peak: load ~98-106 % of rated, oil warms up
        return {"load_current": rated * random.uniform(0.98, 1.06), "oil_temp": random.uniform(74, 80)}
    if kind == "hot_spell":      # hot afternoon, oil runs warm at high-but-normal load
        return {"oil_temp": random.uniform(80, 87), "load_current": rated * random.uniform(0.85, 0.92)}
    # moisture creeping in through a saturated breather
    return {"h2": random.uniform(150, 175), "moisture_ppm": random.uniform(28, 34), "oil_temp": base["oil_temp"] + 5}


def _update_stress(txs: list[dict]) -> None:
    now = time.time()
    for tid in [t for t, s in STRESS.items() if s["until"] <= now]:
        del STRESS[tid]
    cap = max(2, len(txs) // 10)
    if len(STRESS) >= cap or random.random() > STRESS_START_CHANCE:
        return
    eligible = [t for t in txs if t["id"] not in STRESS and t["id"] not in _manual_ids
                and not t["active_fault"] and (t["risk_score"] or 0) < 40]
    if not eligible:
        return
    tx = random.choice(eligible)
    base = BASELINES.get(tx["id"]) or {k: tx[k] for k in SIGNALS}
    kind = random.choice(("peak_load", "hot_spell", "moisture_creep"))
    STRESS[tx["id"]] = {"kind": kind, "targets": _stress_targets(kind, base, tx["capacity_kva"]),
                        "until": now + random.uniform(*STRESS_SECONDS)}


def _target(tx: dict) -> dict:
    base = dict(BASELINES.get(tx["id"]) or {k: tx[k] for k in SIGNALS})
    if tx["active_fault"] in FAULT_TARGETS:
        base.update(FAULT_TARGETS[tx["active_fault"]](base, tx["capacity_kva"]))
    elif tx["id"] in STRESS:
        base.update(STRESS[tx["id"]]["targets"])
    return base


def _step(tx: dict) -> dict:
    tgt = _target(tx)
    new = {}
    for s in SIGNALS:
        cur = tx[s] if tx[s] is not None else tgt[s]
        noise_scale = NOISE[s] * (tgt["load_current"] if s == "load_current" else 1)
        val = cur + (tgt[s] - cur) * APPROACH + random.gauss(0, noise_scale)
        new[s] = round(max(0.0, val), 2)
    return new


def ingest_reading(tx_id: str, reading: dict, tx: dict | None = None) -> dict:
    """Store one reading, recompute risk, record history and maybe trigger the agents.

    `tx` (the current row) can be passed in to save a database round trip.
    """
    tx = tx or db.query_one("SELECT * FROM transformers WHERE id = ?", (tx_id,))
    if not tx:
        raise KeyError(tx_id)
    merged = {**tx, **reading}
    result = risk.evaluate(merged)
    db.update_row("transformers", "id", tx_id, {
        **{s: merged[s] for s in SIGNALS},
        "risk_score": result["risk_score"], "likely_fault": result["likely_fault"],
        "status": result["status"], "updated_at": db.now_iso(),
    })
    HISTORY.setdefault(tx_id, deque(maxlen=90)).append(
        {"t": time.time(), **{s: merged[s] for s in SIGNALS}, "risk": result["risk_score"]})

    # Trigger the agent pipeline once per incident.
    if result["risk_score"] >= RISK_TRIGGER:
        if not db.open_ticket_for_transformer(tx_id):
            agents.trigger_pipeline(tx_id)
    return result


def inject_fault(tx_id: str, fault: str) -> None:
    db.update_row("transformers", "id", tx_id, {"active_fault": fault})


def reset(tx_id: str) -> None:
    """Return a transformer to healthy readings immediately."""
    db.update_row("transformers", "id", tx_id, {"active_fault": None})
    STRESS.pop(tx_id, None)
    base = BASELINES.get(tx_id)
    if base:
        ingest_reading(tx_id, dict(base))


def stop_simulation_for(tx_id: str) -> None:
    _manual_ids.add(tx_id)


def _loop() -> None:
    log.info("Sensor simulator started (every %.1fs)", SIM_INTERVAL_SECONDS)
    while not _stop.is_set():
        try:
            txs = db.query_all("SELECT * FROM transformers")
            _update_stress(txs)
            for tx in txs:
                if tx["id"] not in _manual_ids:
                    ingest_reading(tx["id"], _step(tx), tx)
        except Exception:  # never let the simulator die
            log.exception("Simulator tick failed")
        _stop.wait(SIM_INTERVAL_SECONDS)


def start() -> None:
    threading.Thread(target=_loop, name="simulator", daemon=True).start()


def stop() -> None:
    _stop.set()
