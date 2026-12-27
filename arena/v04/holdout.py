"""Fresh paired writer and recovery tests, plus a short-batch ablation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from unittest.mock import patch

import fluxoptima as flux
from arena.v03 import stress
from simulation.run import write
from .run import ROOT, Live, TIERS

WRITER = range(6100, 6120)
RECOVERY = range(6200, 6220)
SHORT = range(6600, 6620)


def jobs():
    modes = ["prior", "current"]
    return (list(product(["writer"], TIERS, WRITER, modes))
            + list(product(stress.CASES, [1.], RECOVERY, modes))
            + list(product(["steps2050","steps2450"], [1.], SHORT, ["current","no_horizon"])))


def run_one(job):
    case, tier, seed, mode = job
    cls = flux.ResponsiveV3 if mode == "prior" else flux.Responsive
    audit = dict(challenges=0, verified=0, rejected=0, short_batch=0, persistent=0, queued=0)

    class Observed(cls):
        def _set(self, now, cap, reason):
            if reason == "challenge":
                audit["challenges"] += 1
            elif reason in ("verified", "rejected"):
                audit[reason] += 1
            super()._set(now, cap, reason)

        def tick(self, *args):
            super().tick(*args)
            audit.update(getattr(self, "deferred", {}))

        def _admit(self, *args):
            if mode == "no_horizon":
                self._backlog = None
            return super()._admit(*args)

    with patch.object(flux, "Responsive", Observed):
        early = post = ""
        if case == "writer":
            runner = Live(case, seed, 12000, "flux")
            runner.api.jitter = [tier*x for x in runner.api.jitter]
            row = runner.run()
        elif case in stress.CASES:
            row = stress.run_case(case, seed, "current", controller_cls=Observed)
            early, post = row["early_pps"], row["post_pps"]
        else:
            pages = int(case[5:])
            runner = Live("fast", seed, pages, "flux")
            class Short(stress.StressAPI):
                def __init__(self):
                    stress.PageAPI.__init__(self, "fast", seed, pages)
                    self.profile = "steps"
                    self.finished = []
            runner.api = Short()
            row = runner.run()
    return dict(case=case, tier=tier, seed=seed, mode=mode, **audit,
                early_pps=early, post_pps=post, **{k: row[k] for k in
                    ("rows", "seconds", "p95_s", "rows_min", "mean_active", "peak")}, http429=row["rejected"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        rows = []
        for r in pool.map(run_one, jobs()):
            rows.append(r)
            if len(rows)%50 == 0:
                print(len(rows), flush=True)
        write(ROOT/"holdout.csv", rows)
