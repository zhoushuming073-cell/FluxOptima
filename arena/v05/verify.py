"""Validate paired rounds and rebuild the v0.5.0 field comparison. Standard library only."""

import csv
import math
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import mean

ROOT = Path(__file__).resolve().parent
NAMES = {
    "v05": "FluxOptima v0.5.0",
    "adaptive": "adaptive-concurrency",
    "gradient": "Netflix Gradient2",
    "aimd": "Netflix AIMD",
    "pid": "AdaptivePID",
    "scrapy": "Scrapy AutoThrottle",
    "aws": "Botocore adaptive",
    "fixed32": "Fixed 32",
}


def load(folder=ROOT):
    with (folder / "rounds.csv").open(encoding="utf-8", newline="") as source:
        groups = defaultdict(dict)
        for r in csv.DictReader(source):
            group = groups[int(r["round"])]
            m = r["mode"]
            if m not in NAMES or m in group:
                raise ValueError("Unexpected or repeated controller")
            for key in ("position", "jobs", "rows", "requests", "failures", "http429", "route_change"):
                r[key] = int(r[key])
            for key in ("seconds", "final_s", "p95_s", "p99_s"):
                r[key] = float(r[key])
                if not math.isfinite(r[key]) or r[key] < 0:
                    raise ValueError("Invalid time")
            if (r["requests"] != r["jobs"] + r["failures"] or r["jobs"] != 202
                    or not 0 <= r["http429"] <= r["failures"] or r["rows"] <= 0
                    or not 0 < r["p95_s"] <= r["p99_s"] <= r["seconds"]
                    or not 0 <= r["final_s"] <= r["seconds"]
                    or r["route_change"] not in (0, 1)):
                raise ValueError("Inconsistent trial")
            group[m] = r
    if set(groups) != {1, 2, 3, 4}:
        raise ValueError("Expected all four published rounds")
    for number, group in groups.items():
        if set(group) != set(NAMES) or {x["position"] for x in group.values()} != set(range(1, 9)):
            raise ValueError(f"Incomplete round {number}")
        if len({x["rows"] for x in group.values()}) != 1:
            raise ValueError(f"Row count mismatch in round {number}")
    if any(sum(g[m]["position"] for g in groups.values()) != 18 for m in NAMES):
        raise ValueError("Unbalanced controller order")
    return [groups[n] for n in sorted(groups)]


def effects(groups, other):
    pairs = [(g["v05"]["seconds"], g[other]["seconds"]) for g in groups]

    def gain(sample):
        return 100 * (sum(b for _, b in sample) / sum(a for a, _ in sample) - 1)

    wins = sum(a < b for a, b in pairs)
    interval = None
    if len(pairs) >= 4:
        rng = Random(57301)
        estimates = sorted(gain(rng.choices(pairs, k=len(pairs))) for _ in range(3000))
        interval = estimates[74], estimates[2924]
    return gain(pairs), wins, interval


def summary(groups):
    ranking = []
    for mode in NAMES:
        runs = [g[mode] for g in groups]
        rows = sum(r["rows"] for r in runs)
        seconds = sum(r["seconds"] for r in runs)
        ranking.append(dict(mode=mode, name=NAMES[mode], rows=rows, seconds=seconds,
                            rpm=60 * rows / seconds, tail=mean(r["final_s"] for r in runs),
                            failures=sum(r["failures"] for r in runs),
                            http429=sum(r["http429"] for r in runs),
                            changed=sum(r["route_change"] for r in runs)))
    return sorted(ranking, key=lambda r: r["seconds"])


def direct_rounds(groups):
    """Restrict all modes to the same fully direct, failure-free rounds."""
    return [g for g in groups if all(not r["failures"] and not r["route_change"] for r in g.values())]


def main():
    groups = load()
    print(f"{len(groups)} matched rounds. Each controller processed {summary(groups)[0]['rows']:,} rows.")
    direct = direct_rounds(groups)
    print("Direct, failure-free rounds:", [int(g["v05"]["round"]) for g in direct])
    for r in summary(groups):
        print(f"{r['name']:22} {r['rpm']:11,.0f} rows/min  {r['seconds']:8.2f}s"
              f"  mean final 1% {r['tail']:6.3f}s  failed attempts {r['failures']}")
        if r["mode"] == "v05":
            continue
        gain, wins, bounds = effects(groups, r["mode"])
        ci = f"  95% interval [{bounds[0]:+.2f}%, {bounds[1]:+.2f}%]" if bounds else ""
        sensitivity = f"  direct subset {effects(direct, r['mode'])[0]:+.2f}%" if direct else ""
        print(f"  v0.5 relative throughput {gain:+.2f}%  wins {wins}/{len(groups)}{ci}{sensitivity}")


if __name__ == "__main__":
    main()
