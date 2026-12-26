"""Replay the two account-count decisions using only aggregate, local CSV files."""

import csv
from pathlib import Path

from fluxoptima import choose

ROOT = Path(__file__).resolve().parent


def load(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def replay():
    windows = load("windows.csv")
    for cap in (32, 56):
        samples = [
            {
                "slots": int(r["slots"]),
                "ppm": float(r["ppm"]),
                "rows_min": float(r["rows_min"]),
                "p95": float(r["p95"]),
            }
            for r in windows
            if int(r["cap"]) == cap
        ]
        yield cap, choose(samples, stable=8)


if __name__ == "__main__":
    for cap, (winner, summary) in replay():
        print(f"Concurrency {cap}, selected {winner} pools")
        for r in summary:
            print(
                f"  {r['slots']} pools   {r['rows_min']:>10,} rows/min   score change {r['gain']:+.1%}"
            )
    phases = load("phases.csv")

    def speed(r):
        return int(r["rows_published"]) * 60 / int(r["seconds"])

    print("Historical published rows/min, dynamic period vs earlier periods")
    for r in phases[:-1]:
        print(f"  {r['start']}–{r['end']}  {speed(phases[-1]) / speed(r):.3f}x")
