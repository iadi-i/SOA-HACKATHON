"""Build backend/data/dga_profiles.csv from the public UK power-station DGA dataset (real data).

Source: Lewis, Wild & Allcock (2022), "UK Power Station Transformer Dissolved Gas Analysis Data
        (2010-2015)", Zenodo, https://zenodo.org/records/5796243, CC BY 4.0.
        Data provided by EDF Energy Nuclear Generation. Please cite Lewis et al. [2022].
Online gas monitors on 13 UK power-station transformers, roughly one reading per hour, in ppm.

Only HEALTHY units are kept: their readings stay below the dashboard's warning levels, so they can
replay "normal" operation. (Units D, E, H, L and M-Yellow/Blue run with raised gases; G duplicates E.)

Output: one row per complete reading, oldest first, grouped by unit (transformer + phase):
    unit, timestamp, h2, ch4, c2h4, c2h2, water
Rows with any of these gases missing, or with zero H2/CH4/water (monitor offline), are skipped.

Usage:  python scripts/prepare_dga.py "path/to/Lewis et al 2022 DGA data"
"""
import csv
import sys
from datetime import datetime
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "dga_profiles.csv"
GASES = {"Hydrogen": "h2", "Methane": "ch4", "Ethylene": "c2h4", "Acetylene": "c2h2", "Water": "water"}
COLS = ("h2", "ch4", "c2h4", "c2h2", "water")
HEALTHY = {"A-Red", "A-Yellow", "A-Blue", "B-Red", "B-Yellow", "B-Blue",
           "J-Red", "J-Yellow", "J-Blue", "M-Red"}


def read(path: Path) -> dict[str, list[tuple]]:
    tx = path.stem.rsplit("_", 1)[-1]                       # "A" .. "M"
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    phases: dict[str, dict[str, int]] = {}
    for i, h in enumerate(rows[0][1:], 1):
        phase, _, gas = h.rpartition(":")
        gas = gas.strip().split(" (")[0]
        if gas in GASES:
            phases.setdefault(phase.strip() or "MAIN", {})[GASES[gas]] = i
    out = {}
    for phase, idx in phases.items():
        recs = []
        for r in rows[1:]:
            try:
                vals = tuple(float(r[idx[c]]) for c in COLS)
                ts = datetime.strptime(r[0].strip(), "%d/%m/%Y %H:%M")
            except (ValueError, IndexError, KeyError):
                continue
            if vals[0] == 0 or vals[1] == 0 or vals[4] == 0:   # monitor offline / warming up
                continue
            recs.append((ts, vals))
        if recs:
            recs.sort()
            out[f"{tx}-{phase.title().replace(' Phase', '')}"] = recs
    return out


def main(folder: str) -> None:
    units: dict[str, list[tuple]] = {}
    for p in sorted(Path(folder).glob("Lewis_et_al_2022_Transformer_*.csv")):
        units.update(read(p))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["unit", "timestamp", *COLS])
        for unit, recs in units.items():
            if unit not in HEALTHY:
                continue
            for ts, vals in recs:
                w.writerow([unit, ts.strftime("%Y-%m-%d %H:%M"), *(f"{v:g}" for v in vals)])
                n += 1
    print(f"wrote {n} readings from {len(HEALTHY & units.keys())} units to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
