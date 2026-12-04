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

from . import agents, database as db, real_data, risk
from .config import AUTO_FAULTS, REAL_DATA, RISK_TRIGGER, SIM_INTERVAL_SECONDS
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
# Random "stress episodes": exactly STRESS_SLOTS transformers anywhere in the
# fleet are kept in the Watch band (peak load, hot spell or moisture creeping
# in). When an episode ends, or the transformer is fixed (reset / repair
# approved / a real fault injected), that slot pauses 20-40 s and then a new,
# different transformer is chosen at random. The targets are tuned to stay
# BELOW the risk trigger, so these episodes never create tickets or Telegram
# messages on their own; critical faults still come from inject-fault (or
# real sensors).
# ---------------------------------------------------------------------------
STRESS_SLOTS = 2                     # how many transformers are "at risk" at any time
STRESS_SECONDS = (90, 180)           # how long one episode lasts
# Pause after an episode ends / is fixed. Readings then need time to climb into
# the Watch band (~15 s), so the next issue becomes visible ~20-40 s after the fix.
STRESS_PAUSE = (8, 22)
STRESS_STAGGER = 45                  # two episodes never end within this many seconds of each other
STRESS: dict[str, dict] = {}         # tx_id -> {"kind", "targets", "until"}
_stress_pending: list[float] = [0.0] * STRESS_SLOTS   # start times of free slots (0 = start now)
_recent: deque = deque(maxlen=6)     # recently stressed ids, so the next one is somewhere else


def _stress_targets(kind: str, base: dict, kva: float) -> dict:
    rated = risk.rated_current(kva)
    if kind == "peak_load":      # evening / irrigation peak: load ~105-108 % of rated, oil warms up
        return {"load_current": rated * random.uniform(1.05, 1.08), "oil_temp": random.uniform(79, 82)}
    if kind == "hot_spell":      # hot afternoon, oil runs warm at high-but-normal load
        return {"oil_temp": random.uniform(86, 89), "load_current": rated * random.uniform(0.88, 0.92)}
    # moisture creeping in through a saturated breather
    return {"h2": random.uniform(160, 180), "moisture_ppm": random.uniform(32, 35), "oil_temp": base["oil_temp"] + 5}


def _end_stress(tx_id: str) -> None:
    """Free a stress slot; the next episode starts after a short pause."""
    if STRESS.pop(tx_id, None) is not None:
        _stress_pending.append(time.time() + random.uniform(*STRESS_PAUSE))


def _update_stress(txs: list[dict]) -> None:
    now = time.time()
    by_id = {t["id"]: t for t in txs}
    for tid in list(STRESS):
        tx = by_id.get(tid)
        # episode over, transformer gone, or a real fault took over -> free the slot
        if STRESS[tid]["until"] <= now or not tx or tx["active_fault"]:
            _end_stress(tid)
    _stress_pending.sort()
    while _stress_pending and _stress_pending[0] <= now and len(STRESS) < STRESS_SLOTS:
        eligible = [t for t in txs if t["id"] not in STRESS and t["id"] not in _manual_ids
                    and t["id"] not in _recent and not t["active_fault"] and (t["risk_score"] or 0) < 40]
        if not eligible:
            _stress_pending[0] = now + 5   # try again shortly
            break
        _stress_pending.pop(0)
        tx = random.choice(eligible)
        base = BASELINES.get(tx["id"]) or {k: tx[k] for k in SIGNALS}
        kind = random.choice(("peak_load", "hot_spell", "moisture_creep"))
        until = now + random.uniform(*STRESS_SECONDS)
        # Stagger: if another episode would end at about the same time, run this one longer,
        # so the slots never pause together and at least one transformer is always at risk.
        if any(abs(s["until"] - until) < STRESS_STAGGER for s in STRESS.values()):
            until = max(s["until"] for s in STRESS.values()) + STRESS_STAGGER + random.uniform(0, 30)
        STRESS[tx["id"]] = {"kind": kind, "targets": _stress_targets(kind, base, tx["capacity_kva"]), "until": until}
        _recent.append(tx["id"])
        log.info("Stress episode: %s (%s) %s", tx["id"], tx["village"], kind)


# ---------------------------------------------------------------------------
# Automatic critical faults (demo mode, config.AUTO_FAULTS). A real fault type is
# set on a random transformer, so readings climb past the risk trigger and the
# normal agent pipeline runs (ticket + Telegram work order). Each time a fault
# is resolved (repair approved or Reset), 2-3 new ones follow after a 20-40 s
# pause, a few seconds apart: always on different transformers, in different
# places, with fault types that differ from the ones currently active.
# AUTO_FAULT_MAX caps how many can be critical at once.
# ---------------------------------------------------------------------------
AUTO_FAULT_FIRST = 2                 # faults started when the simulator finds none active
AUTO_FAULT_FOLLOW = (2, 3)           # new faults queued per resolved fault
AUTO_FAULT_PAUSE = (20, 40)          # seconds after a resolution before the next fault
AUTO_FAULT_GAP = (6, 14)             # seconds between faults of the same wave
AUTO_FAULT_MAX = 4                   # never more than this many active faults at once
_fault_queue = 0                     # faults waiting to be started
_fault_next_at = 0.0
_fault_prev: set[str] | None = None  # transformers with an active fault on the previous tick
_fault_recent_tx: deque = deque(maxlen=12)
_fault_recent_kind: deque = deque(maxlen=2)


def _update_auto_faults(txs: list[dict]) -> None:
    global _fault_queue, _fault_next_at, _fault_prev
    if not AUTO_FAULTS:
        return
    now = time.time()
    active = {t["id"]: t["active_fault"] for t in txs if t["active_fault"]}
    if _fault_prev is None:                       # first tick after start-up
        if not active:
            _fault_queue, _fault_next_at = AUTO_FAULT_FIRST, now + 15
    else:
        resolved = _fault_prev - active.keys()
        if resolved:
            _fault_queue += sum(random.randint(*AUTO_FAULT_FOLLOW) for _ in resolved)
            _fault_next_at = max(_fault_next_at, now + random.uniform(*AUTO_FAULT_PAUSE))
    _fault_prev = set(active)

    if _fault_queue <= 0 or now < _fault_next_at:
        return
    if len(active) >= AUTO_FAULT_MAX:            # full: drop what is queued, more follow on the next resolution
        _fault_queue = 0
        return
    busy_kinds = set(active.values())
    kinds = [k for k in VALID_FAULTS if k not in busy_kinds and k not in _fault_recent_kind]         or [k for k in VALID_FAULTS if k not in busy_kinds] or list(VALID_FAULTS)
    candidates = [t for t in txs if not t["active_fault"] and t["id"] not in _manual_ids
                  and t["id"] not in _fault_recent_tx and t["id"] not in STRESS and (t["risk_score"] or 0) < 40]
    random.shuffle(candidates)
    tx = next((t for t in candidates[:8] if not db.open_ticket_for_transformer(t["id"])), None)
    if not tx:
        _fault_next_at = now + 5
        return
    kind = random.choice(kinds)
    inject_fault(tx["id"], kind)
    _fault_recent_tx.append(tx["id"])
    _fault_recent_kind.append(kind)
    _fault_prev.add(tx["id"])
    _fault_queue -= 1
    _fault_next_at = now + random.uniform(*AUTO_FAULT_GAP)
    log.info("Auto fault: %s (%s) %s; %d more queued", tx["id"], tx["village"], kind, _fault_queue)


REAL_SIGNALS = ("oil_temp", "load_current")   # replayed from real transformer data when REAL_DATA is on


def _healthy(tx_id: str, fallback: dict) -> dict:
    """Healthy operating point; load and oil temperature follow real data when available."""
    base = dict(BASELINES.get(tx_id) or fallback)
    if REAL_DATA:
        base.update(real_data.current(tx_id, base) or {})
    return base


def _target(tx: dict) -> dict:
    base = _healthy(tx["id"], {k: tx[k] for k in SIGNALS})
    if tx["active_fault"] in FAULT_TARGETS:
        base.update(FAULT_TARGETS[tx["active_fault"]](base, tx["capacity_kva"]))
    elif tx["id"] in STRESS:
        base.update(STRESS[tx["id"]]["targets"])
    return base


def _step(tx: dict) -> dict:
    tgt = _target(tx)
    disturbed = bool(tx["active_fault"]) or tx["id"] in STRESS
    new = {}
    for s in SIGNALS:
        cur = tx[s] if tx[s] is not None else tgt[s]
        noise_scale = NOISE[s] * (tgt["load_current"] if s == "load_current" else 1)
        approach = APPROACH
        if REAL_DATA and s in REAL_SIGNALS and real_data.available():
            noise_scale = 0.0                  # real data carries its own noise
            if not disturbed:
                approach = 1.0                 # healthy: show the real reading as it is
        val = cur + (tgt[s] - cur) * approach + random.gauss(0, noise_scale)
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
    _end_stress(tx_id)


def reset(tx_id: str) -> None:
    """Return a transformer to healthy readings immediately."""
    db.update_row("transformers", "id", tx_id, {"active_fault": None})
    _end_stress(tx_id)
    if tx_id in BASELINES:
        ingest_reading(tx_id, _healthy(tx_id, BASELINES[tx_id]))


def stop_simulation_for(tx_id: str) -> None:
    _manual_ids.add(tx_id)


def _loop() -> None:
    log.info("Sensor simulator started (every %.1fs)", SIM_INTERVAL_SECONDS)
    while not _stop.is_set():
        try:
            txs = db.query_all("SELECT * FROM transformers")
            _update_stress(txs)
            _update_auto_faults(txs)
            for tx in txs:
                if tx["id"] not in _manual_ids:
                    ingest_reading(tx["id"], _step(tx), tx)
                    if REAL_DATA:
                        real_data.advance(tx["id"])   # next real 15-minute reading
        except Exception:  # never let the simulator die
            log.exception("Simulator tick failed")
        _stop.wait(SIM_INTERVAL_SECONDS)


def start() -> None:
    threading.Thread(target=_loop, name="simulator", daemon=True).start()


def stop() -> None:
    _stop.set()
