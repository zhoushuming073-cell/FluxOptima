"""Offline matched benchmark. Run from the root with python -m arena.v06.run."""
import argparse
import itertools
import math
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import fluxoptima as f
from arena.run import Peer, paced_group
from simulation.run import Baseline, Runner, write
from .workloads import WIRE, FIFO, Wire, Tandem

OPTIONS = {"pool": f.PoolFeedback(), "feedback": f.Feedback(),
           "budget": f.BudgetFeedback(economize=True),
           "cost": f.Feedback(cost_aware=True), "default": None}
EXTERNAL = ("adaptive", "gradient", "aimd", "pid", "scrapy", "aws")
MODES = (*OPTIONS, *EXTERNAL, "fixed32", "fixed64", "vegas")


class Ticket:
    def __init__(self, driver, page, slot):
        self.d, self.slot = driver, slot
        self.start = driver.api.now
        self.ready = False
        self.setting = driver.policy.ticket() if driver.policy else None
        driver.api.send(page, slot, self.complete)
        self.setup = driver.api.cost

    def complete(self, code, rows, delay):
        self.code, self.rows, self.delay = code, rows, delay
        self.ready = True

    def done(self):
        return self.ready

    def result(self):
        d = self.d
        latency = d.api.now - self.start
        d.active -= 1
        d.pending[self.slot] -= 1
        d.busy += latency
        if self.setting is not None:
            d.policy.observe(self.setting, latency, self.code == 200)
        if self.code == 429:
            d.cool[self.slot] = d.api.now + self.delay
            d.retries += 1
            raise f.Throttled(self.delay)
        assert self.code == 200
        return f.PageResult(self.rows, self.setup)


class Driver(Runner):
    def __init__(self, api, mode):
        self.api, self.mode, self.policy = api, mode, None
        self.reset()

    def reset(self):
        self.active = self.peak = self.retries = self.slot_peak = self.max60 = 0
        self.busy = 0.
        self.cool = [0.] * 8
        self.pending = [0] * 8
        self.times = [[] for _ in range(8)]
        self.left = [0] * 8

    def controller(self, db, now, count):
        self.policy = (Peer(self.mode, count, self.api) if self.mode in EXTERNAL
                       else Baseline(self.mode, count))
        return self.policy

    def submit(self, fn, page, slot):
        t = self.api.now
        times = self.times[slot]
        assert t >= self.cool[slot] - 1e-8
        assert not times or t - times[-1] >= .3125 - 1e-8
        assert len(times) < 192 or t - times[-192] >= 60 - 1e-8
        times.append(t)
        while t - times[self.left[slot]] >= 60 - 1e-8:
            self.left[slot] += 1
        self.max60 = max(self.max60, len(times)-self.left[slot])
        self.active += 1
        self.pending[slot] += 1
        self.peak = max(self.peak, self.active)
        self.slot_peak = max(self.slot_peak, self.pending[slot])
        assert self.slot_peak <= 10 and self.peak <= 80
        if self.policy:
            self.policy.group = slot
        self.last = t
        return Ticket(self, page, slot)


def trial(key, mode):
    family, scene, n, seed = key
    d = Driver(None, mode)
    mods = dict(time=d, wait=d.wait, ThreadPoolExecutor=d.executor, AutoTune=d.controller)
    if mode in ("scrapy", "aws"):
        mods["_Group"] = paced_group(d)
    opts = dict(feedback=OPTIONS[mode]) if mode in OPTIONS else dict(classic=True)
    warm = 0
    start = 0.
    prior = family == "wire" and scene in ("warm", "drift")
    with patch.multiple(f, **mods), f.Scheduler([200]*8, **opts) as scheduler:
        for part in ([0, 1] if prior else [1]):
            count = n if part else min(n, 800)
            d.reset()
            api = d.api = (Wire(scene, seed, count, part, start, warm)
                           if family == "wire" else Tandem(scene, seed, count))
            rows = scheduler.run(range(count), None, environment="same",
                                 warm_connections=api.warm)
            assert rows == sum(api.rows) and len(api.latencies) == count
            assert all(api.saved) and not (api.inflight or api.events or api.violations)
            assert not (d.active or any(d.pending))
            failures = len({*range(96, count, 223), count-2}) if scene == "fault" else 0
            assert d.retries == failures
            assert sum(map(len, d.times)) == count + failures
            if not part:
                warm, start = min(api.warm, 40), api.now + 65
    elapsed = api.now - start
    return dict(model=family, scene=scene, jobs=n, seed=seed, mode=mode, rows=rows,
                seconds=elapsed, rows_s=rows/elapsed, active=d.busy/elapsed,
                p95_s=sorted(api.latencies)[math.ceil(n*.95)-1], drain_s=api.now-d.last,
                peak=d.peak, slot_peak=d.slot_peak, max60=d.max60, retries=d.retries,
                attempts=n+d.retries, by_pool=" ".join(str(len(v)) for v in d.times))


def one(job):
    key, mode = job
    try:
        return trial(key, mode)
    except Exception as exc:
        raise RuntimeError(job) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        raise SystemExit("Use assertions and a new output path")
    jobs = []
    for model, scenes in (("wire", WIRE), ("fifo", FIFO)):
        scenarios = scenes if not args.smoke else (["fault", "warm"] if model == "wire" else ["mixed"])
        ns = [200, 2000] if args.smoke else [200, 2000, 10000]
        seeds = [81000] if args.smoke else range(81001, 81007)
        jobs.extend(itertools.product(itertools.product([model], scenarios, ns, seeds), MODES))
    rows = []
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        for i, result in enumerate(pool.map(one, jobs), 1):
            rows.append(result)
            if i % 280 == 0:
                print(i, "/", len(jobs), flush=True)
    write(args.output, rows)
    print("Complete", len(rows))


if __name__ == "__main__":
    main()
