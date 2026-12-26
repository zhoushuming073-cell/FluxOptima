"""Replay the previous default at the new seeds for the regression gate."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from .run import ROOT, SEEDS, TIERS, CASES, PAGES, write
from arena.v02.run import Sweep


def trial(job):
    tier, case, seed = job
    runner = Sweep(case, seed, PAGES, "flux")
    runner.api.jitter = [x*tier for x in runner.api.jitter]
    return dict(tier=tier, case=case, seed=seed, mode="flux", pages=PAGES, **runner.run())


if __name__ == "__main__":
    with ProcessPoolExecutor(2) as pool:
        rows = list(pool.map(trial, sorted(product(TIERS, CASES, SEEDS))))
    write(ROOT/"reference.csv", rows)
