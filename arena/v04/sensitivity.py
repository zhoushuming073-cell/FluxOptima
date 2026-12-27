"""Exploratory replay with controller-visible output sizes masked, work unchanged."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from unittest.mock import patch

import fluxoptima as flux
from .holdout import WRITER, run_one
from .run import ROOT, TIERS, write


def replay(job):
    class Masked(flux.Responsive):
        def tick(self, now, samples, groups, active, *args):
            masked = [(t, status, dt, 1, pool) for t,status,dt,_,pool in samples]
            super().tick(now, masked, groups, active, *args)

    with patch.object(flux, "Responsive", Masked):
        row = run_one(job)
    row["mode"] = "masked"
    return row


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as pool:
        rows = list(pool.map(replay,product(["writer"],TIERS,WRITER,["current"])))
    write(ROOT/"masked.csv",rows)
