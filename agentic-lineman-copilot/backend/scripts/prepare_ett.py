"""Build backend/data/ett_profiles.csv from the public ETT dataset (real transformer data).

Source: ETDataset by Zhou et al. (Informer, AAAI 2021), CC BY 4.0
        https://github.com/zhouhaoyi/ETDataset  (ETT-small/ETTm1.csv, ETTm2.csv)
Two real distribution transformers in China, one reading every 15 minutes, 2016-07-01 .. 2018-06-26.

Output columns (raw real values, only combined and rounded):
    date, m1_load, m1_ot, m2_load, m2_ot
    *_load = |HUFL| + |MUFL| + |LUFL|   (useful load magnitude; negative values in ETT are reverse flow)
    *_ot   = OT, measured oil temperature in deg C

Usage:  python scripts/prepare_ett.py path/to/ETTm1.csv path/to/ETTm2.csv
"""
import csv
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "ett_profiles.csv"


def read(path: str) -> list[tuple[str, float, float]]:
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            load = abs(float(r["HUFL"])) + abs(float(r["MUFL"])) + abs(float(r["LUFL"]))
            rows.append((r["date"], load, float(r["OT"])))
    return rows


def main(m1: str, m2: str) -> None:
    a, b = read(m1), read(m2)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "m1_load", "m1_ot", "m2_load", "m2_ot"])
        for (d, l1, o1), (_, l2, o2) in zip(a, b):
            w.writerow([d, f"{l1:.2f}", f"{o1:.2f}", f"{l2:.2f}", f"{o2:.2f}"])
    print(f"wrote {min(len(a), len(b))} rows to {OUT}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
