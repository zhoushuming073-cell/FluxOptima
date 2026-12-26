"""Matched latency sweep of the shipped default against six external controls."""
import argparse
from unittest.mock import patch

import fluxoptima as flux
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from random import Random

from arena.run import Match, NAMES, CASES, PAGES, write

TIERS = (.7, 1., 1.4)
SEEDS = range(720, 726)
ROOT = Path(__file__).resolve().parent


class Sweep(Match):
    def run(self):
        # Keep historical scores reproducible after the public default changes.
        if self.mode == "flux":
            with patch.object(flux, "Responsive", flux.ResponsiveV2):
                return super().run()
        return super().run()

    def scheduler_options(self):
        if self.mode == "flux":
            self.policy = None  # no external observer, use the archived default
            return {}
        return super().scheduler_options()


def trial(job):
    tier, case, seed, mode = job
    runner = Sweep(case, seed, PAGES, mode)
    runner.api.jitter = [x*tier for x in runner.api.jitter]
    return dict(tier=tier, case=case, seed=seed, mode=mode, pages=PAGES, **runner.run())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--modes", nargs="+", choices=NAMES, default=list(NAMES))
    ap.add_argument("--output", type=Path, default=ROOT/"trials.csv")
    args = ap.parse_args()
    jobs = list(product(TIERS, CASES, SEEDS, args.modes))
    Random(218).shuffle(jobs)
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        data = []
        for row in pool.map(trial, jobs):
            data.append(row)
            if len(data) % 50 == 0:
                print(len(data), flush=True)
    write(args.output, sorted(data, key=lambda r: (r["tier"], r["case"], r["seed"], r["mode"])))
    print(f"{len(data)} validated runs")


if __name__ == "__main__":
    main()
