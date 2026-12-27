"""Recompute paired throughput effects from the public aggregate timings."""

import csv
from pathlib import Path
from random import Random
from statistics import mean


def comparison(pairs):
    rng = Random(57301)

    def gain(sample):
        return 100 * (sum(b for a, b in sample) / sum(a for a, b in sample) - 1)

    estimates = sorted(gain(rng.choices(pairs, k=len(pairs))) for _ in range(3000))
    return gain(pairs), estimates[74], estimates[2924], sum(a < b for a, b in pairs)


def main():
    rounds = {}
    with Path(__file__).with_name("v05-rounds.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            group = rounds.setdefault(int(row["round"]), {})
            if row["controller"] in group:
                raise ValueError("Repeated controller in a round")
            group[row["controller"]] = row
    modes = ("v05", "v04", "gradient", "fixed32")
    if set(rounds) != set(range(1, 9)):
        raise ValueError("Expected eight complete rounds")
    groups = [rounds[n] for n in sorted(rounds)]
    for group in groups:
        if set(group) != set(modes) or len({r["rows"] for r in group.values()}) != 1:
            raise ValueError("Unmatched workloads")
    for mode in modes:
        times = [float(g[mode]["seconds"]) for g in groups]
        rows = sum(int(g[mode]["rows"]) for g in groups)
        tail = mean(float(g[mode]["tail_s"]) for g in groups)
        print(f"{mode:9s}  {60 * rows / sum(times):,.0f} rows/min  mean final 1% {tail:.3f}s")
        if mode != "v05":
            pairs = [(float(g["v05"]["seconds"]), t) for g, t in zip(groups, times)]
            effect, low, high, wins = comparison(pairs)
            print(f"  v0.5 gain {effect:+.2f}%  95% CI [{low:+.2f}%, {high:+.2f}%]  wins {wins}/8")


if __name__ == "__main__":
    main()
