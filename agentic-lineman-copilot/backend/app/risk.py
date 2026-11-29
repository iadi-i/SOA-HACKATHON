"""Predictive layer: risk score + likely fault from sensor readings.

This is a transparent, rule-based model (thresholds loosely follow IEEE C57.104
DGA guidance). It is deliberately isolated behind `evaluate()` so a trained ML
model can replace it later without touching the simulator, agents or API.

    >>> evaluate(reading_dict) -> {"risk_score", "likely_fault", "status", "reasons", "failure_prob_30d"}

# ML-PLUG-IN POINT ------------------------------------------------------------
# To use a real model: load it once at import time (joblib / onnx), build a
# feature vector from the same keys, and return the same dict shape.
# ---------------------------------------------------------------------------
"""
import math

# (normal level, critical level) per signal. Severity ramps 0 -> 1 between them.
THRESHOLDS = {
    "oil_temp":     (70.0, 100.0),   # deg C, top-oil
    "load_ratio":   (0.90, 1.30),    # load current / rated current
    "h2":           (100.0, 500.0),  # ppm
    "ch4":          (80.0, 300.0),
    "c2h4":         (60.0, 250.0),
    "c2h2":         (2.0, 25.0),
    "moisture_ppm": (20.0, 40.0),
    "pd_level":     (150.0, 700.0),  # pC
}
# How strongly a fully-severe signal alone pushes the risk score.
WEIGHTS = {"oil_temp": 0.80, "load_ratio": 0.80, "h2": 0.75, "ch4": 0.70, "c2h4": 0.88,
           "c2h2": 0.95, "moisture_ppm": 0.60, "pd_level": 0.82}

LABELS = {
    "oil_temp": "Oil temperature", "load_ratio": "Load current", "h2": "Hydrogen (H2)",
    "ch4": "Methane (CH4)", "c2h4": "Ethylene (C2H4)", "c2h2": "Acetylene (C2H2)",
    "moisture_ppm": "Moisture in oil", "pd_level": "Partial discharge",
}
UNITS = {"oil_temp": "°C", "h2": "ppm", "ch4": "ppm", "c2h4": "ppm", "c2h2": "ppm",
         "moisture_ppm": "ppm", "pd_level": "pC"}

FAULT_EXPLANATIONS = {
    "Arcing": "Acetylene (C2H2) is rising. Acetylene forms only at very high energy, which points to arcing inside the tank.",
    "Severe overheating": "Ethylene (C2H4) is high, a sign of oil or paper insulation overheating above ~300 °C (hot spot or bad joint).",
    "Moderate overheating": "Methane (CH4) is elevated, typical of low-to-moderate thermal faults in the oil.",
    "Partial discharge": "Hydrogen is rising together with partial-discharge activity, meaning insulation is breaking down electrically.",
    "Moisture or low-energy discharge": "Hydrogen and moisture are rising without PD activity; the oil is likely absorbing moisture (check the silica gel breather).",
    "Overload": "Load current is above the rated value and the oil is heating up; the transformer is overloaded.",
    "None": "All readings are within normal limits.",
}


def rated_current(capacity_kva: float) -> float:
    return capacity_kva * 1.333  # 433 V three-phase LV side


def _severity(value: float, normal: float, critical: float) -> float:
    return max(0.0, min(1.0, (value - normal) / (critical - normal)))


def _likely_fault(r: dict, sev: dict) -> str:
    # Order matters: most energetic / dangerous signature first (as specified).
    if r["c2h2"] >= 5:
        return "Arcing"
    if r["c2h4"] >= 100:
        return "Severe overheating"
    if r["ch4"] >= 120:
        return "Moderate overheating"
    if r["h2"] >= 150 and r["pd_level"] >= 250:
        return "Partial discharge"
    if r["h2"] >= 150:
        return "Moisture or low-energy discharge"
    if sev["load_ratio"] > 0.25:
        return "Overload"
    if max(sev.values()) > 0.3:  # something is drifting but no clear signature yet
        return "Under observation"
    return "None"


def evaluate(r: dict) -> dict:
    """r needs: capacity_kva, oil_temp, load_current, h2, ch4, c2h4, c2h2, moisture_ppm, pd_level."""
    values = {k: r[k] for k in THRESHOLDS if k != "load_ratio"}
    values["load_ratio"] = r["load_current"] / rated_current(r["capacity_kva"])
    sev = {k: _severity(values[k], *THRESHOLDS[k]) for k in THRESHOLDS}

    # Noisy-OR combination: independent risk contributions, never above 100.
    survive = 1.0
    for k, s in sev.items():
        survive *= (1 - WEIGHTS[k] * s)
    score = round(min(100.0, 5 + 95 * (1 - survive)), 1)

    status = "Critical" if score >= 70 else "Watch" if score >= 40 else "Healthy"
    fault = _likely_fault(r, sev)

    reasons = []
    for k in sorted(sev, key=sev.get, reverse=True):
        if sev[k] < 0.15:
            continue
        if k == "load_ratio":
            reasons.append(f"Load current is {values[k]*100:.0f}% of rated ({r['load_current']:.0f} A).")
        else:
            reasons.append(f"{LABELS[k]} is {values[k]:.1f} {UNITS[k]} (normal below {THRESHOLDS[k][0]:.0f}).")

    return {
        "risk_score": score,
        "likely_fault": fault,
        "status": status,
        "reasons": reasons,
        "explanation": FAULT_EXPLANATIONS.get(fault, "Several readings are drifting from normal; keep under watch."),
        "failure_prob_30d": failure_probability_30d(score),
    }


def failure_probability_30d(risk_score: float) -> float:
    """Map risk 0-100 to a 30-day failure probability (logistic curve, illustrative calibration)."""
    return round(100 / (1 + math.exp(-(risk_score - 65) / 9)), 1)
