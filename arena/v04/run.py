"""Production default, locked peer inputs, optional full external replay."""
import argparse
import csv
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

from arena.v03.run import CASES, NAMES, SEEDS, TIERS, PAGES
from arena.run import Match
from simulation.run import write

ROOT = Path(__file__).parent


class Live(Match):
    def scheduler_options(self):
        if self.mode == "flux":
            self.policy = None
            return {}
        return super().scheduler_options()


def trial(job):
    tier, case, seed, mode = job
    runner = Live(case, seed, PAGES, mode)
    runner.api.jitter = [tier*x for x in runner.api.jitter]
    return dict(tier=tier, case=case, seed=seed, mode=mode, pages=PAGES, **runner.run())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--fresh", action="store_true", help="repeat all external controllers")
    args = ap.parse_args()
    with (ROOT.parent/"v03"/"trials.csv").open() as f:
        archived = {(float(d["tier"]),d["case"],int(d["seed"]),d["mode"]): d
                    for d in csv.DictReader(f) if d["mode"] != "flux"}
    jobs = list(product(TIERS, CASES, SEEDS, NAMES if args.fresh else ["flux"]))
    if not args.fresh:
        jobs += list(product([1.], ["throttle","writer"], [3100], list(NAMES)[1:]))
    rows = [] if args.fresh else list(archived.values())
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        for n, (key, result) in enumerate(zip(jobs, pool.map(trial, jobs)), 1):
            if args.fresh or key[3] == "flux":
                rows.append(result)
            elif {k: str(v) for k,v in result.items()} != archived[key]:
                raise ValueError(f"Archived peer differs at {key}. Re-run with --fresh.")
            if n % 50 == 0:
                print(n, flush=True)
    write(ROOT/"trials.csv", sorted(rows, key=lambda r:
          (float(r["tier"]), r["case"], int(r["seed"]), r["mode"])))
    print(len(rows), "scored,", len(jobs), "executed")


if __name__ == "__main__":
    main()
