"""Paired drift and recovery diagnostics. Run one trial per process at a time."""
from unittest.mock import patch

import fluxoptima as flux
from simulation.api import PageAPI, POOLS, RPM
from arena.run import Match, NAMES

CASES = ("drift", "steps", "relief", "busy")
LOCAL = ("current", "prior", "refresh")
PEERS = tuple(m for m in NAMES if m != "flux")
PAGES = 5000
PACED_PPS = POOLS * int(.96 * RPM) / 60
START, STOP = 100, 180


def service(case, t, outstanding):
    """Service in seconds before the same per-page jitter in every case."""
    if case == "drift":
        return 1.4 + .42 * min(1., max(0., (t - 20) / 70))
    if case == "steps":
        return 1.4 if t < 35 else 1.61 if t < 70 else 1.82
    if case in ("relief", "busy"):
        pressure = case == "busy" or t < 90
        return 1.65 + (.006 * max(0, outstanding - 30)**2 if pressure else 0.)
    raise ValueError(case)


class StressAPI(PageAPI):
    """Reuse PageAPI's unit base, quota checks and event queue."""
    def __init__(self, case, seed):
        super().__init__("fast", seed, PAGES)
        self.profile = case
        self.finished = []

    def send(self, page, pool, done):
        def record(status, rows, delay):
            if status == 200:
                self.finished.append(self.now)
            done(status, rows, delay)

        # PageAPI snapshots the service multiplier synchronously at dispatch.
        # Restore jitter so a retry never compounds the previous multiplier.
        jitter = self.jitter[page]
        self.jitter[page] = jitter * service(self.profile, self.now, self.inflight + 1)
        try:
            super().send(page, pool, record)
        finally:
            self.jitter[page] = jitter


class Diagnostic(Match):
    def __init__(self, case, seed, mode):
        self.api = StressAPI(case, seed)
        self.mode = "flux" if mode in LOCAL else mode
        self.policy = None

    def scheduler_options(self):
        return {} if self.mode == "flux" else super().scheduler_options()


def run_case(case, seed, mode, *, controller_cls=None):
    """The controller sees dispatched requests only. Measure on a fixed clock."""
    if case not in CASES or mode not in LOCAL + PEERS:
        raise ValueError((case, mode))
    runner = Diagnostic(case, seed, mode)
    history = []
    if mode in LOCAL:
        controller = controller_cls or (flux.ResponsiveV3 if mode == "current" else flux.ResponsiveV2)

        class Observed(controller):
            next_refresh = 30.

            def tick(self, now, *args, **kwargs):
                if mode == "refresh" and now >= self.next_refresh:
                    self.baseline = None
                    self.next_refresh += 30.
                super().tick(now, *args, **kwargs)
                if not history or self.cap != history[-1][1]:
                    history.append((now, self.cap))

        with patch.object(flux, "Responsive", Observed):
            stats = runner.run()
    else:
        stats = runner.run()
    completed = runner.api.finished
    if len(completed) != PAGES or completed[-1] < STOP or (mode in LOCAL and not history):
        raise AssertionError("Missing data or truncated observation window")

    def rate(lo, hi):
        return sum(lo <= t < hi for t in completed) / (hi - lo)

    post = rate(START, STOP)
    # Count a cap adjustment at the left endpoint, never the initial setting.
    changes = [t for t, _ in history[1:] if START <= t < STOP]
    # Cap diagnostics apply only to the three local, tick-based controllers.
    cap = next((n for t, n in reversed(history) if t < STOP), "")
    return dict(case=case, seed=seed, mode=mode, pages=PAGES,
                post_pps=round(post, 6), post_util=round(post / PACED_PPS, 6),
                early_pps=round(rate(START, 130), 6),
                late_pps=round(rate(150, STOP), 6),
                post_changes=len(changes) if history else "", end_cap=cap, **stats)


SEEDS = range(4200, 4220)


def trial(job):
    return run_case(*job)


def main():
    import argparse
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    from itertools import product
    from pathlib import Path
    from simulation.run import write

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--modes", nargs="+", choices=LOCAL + PEERS, default=LOCAL + PEERS)
    ap.add_argument("--output", type=Path, default=Path(__file__).with_name("stress.csv"))
    args = ap.parse_args()
    jobs = list(product(CASES, SEEDS, args.modes))
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        rows = []
        for r in pool.map(trial, jobs):
            rows.append(r)
            if len(rows) % 100 == 0:
                print(len(rows), flush=True)
    write(args.output, sorted(rows, key=lambda r: (r["case"], r["seed"], r["mode"])))
    print(f"{len(rows)} completed", flush=True)


if __name__ == "__main__":
    main()
