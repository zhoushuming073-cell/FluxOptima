"""Run from repository root with python -m simulation.run --workers 4."""
import argparse
import csv
import math
import statistics
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from random import Random
from unittest.mock import patch

from adaptive_concurrency.adaptive import AdaptiveConfig, Controller, Observation

import fluxoptima as flux
from .api import CASES, POOLS, RPM, PageAPI

MODES = ("fixed16", "fixed32", "fixed64", "fixed80", "aimd", "vegas",
         "adaptive", "pools", "concurrency", "full")
NATIVE = flux.AutoTune


class Baseline:
    """Fixed limits or transparent textbook-inspired heuristics (not vendor ports)."""
    def __init__(self, mode, count):
        self.mode = mode
        self.pool = self
        self.count = count
        self.cap = int(mode[5:]) if mode.startswith("fixed") else 32
        self.last = self.reference = 0.
        if mode == "adaptive":
            self.ctl = Controller(AdaptiveConfig(workers=32, min_workers=16, max_workers=80,
                                                 batch_size=1, max_batch_size=1))

    def ticket(self):
        return self.ctl.setting if self.mode == "adaptive" else None

    def observe(self, ticket, latency, ok):
        if ticket is not None:
            self.ctl.observe(Observation(ticket, 1, latency, ok, size_fault=False))
            self.cap = self.ctl.setting.workers

    def tick(self, now, samples, *args):
        if self.mode not in ("aimd", "vegas"):
            return
        batch = [s for s in samples if s[0] > self.last]
        self.last = now
        if not batch:
            return
        if any(s[1] == 429 for s in batch):
            self.cap = max(16, self.cap // 2)
            return
        if self.mode == "aimd":
            self.cap = min(80, self.cap + 1)
            return
        rtt = statistics.mean(s[2] for s in batch)
        self.reference = min(self.reference or rtt, rtt)
        queue = self.cap * (1 - self.reference / rtt)
        self.cap = max(16, min(80, self.cap + (queue < 2) - (queue > 6)))


class ConcurrencyOnly(NATIVE):
    def tick(self, *args):
        self.pool.due = 1e12
        super().tick(*args)


class PoolsOnly(NATIVE):
    def decide(self, now, sample):
        if self.pool.plan:
            super().decide(now, sample)
        else:
            self.reset(now)


class Request:
    def __init__(self, runner, page, group):
        self.ready = False
        self.policy = runner.policy
        self.ticket = self.policy.ticket() if isinstance(self.policy, Baseline) else None
        self.api = runner.api
        self.start = self.api.now
        self.api.send(page, group, self.complete)

    def complete(self, status, rows, delay):
        self.ready = True
        self.status, self.rows, self.delay = status, rows, delay

    def done(self):
        return self.ready

    def result(self):
        if self.ticket is not None:
            self.policy.observe(self.ticket, self.api.now - self.start, self.status == 200)
        if self.status == 429:
            raise flux.Throttled(self.delay)
        return self.rows


class Runner:
    """Substitute virtual I/O and clock in the real Scheduler.run loop."""
    def __init__(self, case, seed, pages, mode):
        self.api = PageAPI(case, seed, pages)
        self.mode = mode

    def scheduler_options(self):
        # Preserve the archived tournament's controller injection point.
        return {"classic": True}

    def monotonic(self):
        return self.api.now

    def time(self):
        return 1700000000 + self.api.now

    def sleep(self, seconds):
        self.api.advance(self.api.now + seconds)

    def wait(self, active, timeout, return_when):
        self.api.advance(self.api.now + timeout, lambda: any(f.ready for f in active))

    def executor(self, max_workers):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def submit(self, fn, page, group):
        return fn(self, page, group)

    def controller(self, db, now, count):
        cls = {"full": NATIVE, "concurrency": ConcurrencyOnly, "pools": PoolsOnly}.get(self.mode)
        self.policy = cls(db, now, count) if cls else Baseline(self.mode, count)
        return self.policy

    def run(self):
        api = self.api
        with patch.multiple(flux, time=self, wait=self.wait, ThreadPoolExecutor=self.executor,
                            AutoTune=self.controller), flux.Scheduler(
                                [RPM] * POOLS, **self.scheduler_options()) as scheduler:
            rows = scheduler.run(range(len(api.rows)), Request)
        if (rows != sum(api.rows) or not all(api.saved) or api.events or api.inflight
                or api.violations or api.peak > 80):
            raise AssertionError("Invalid schedule or incomplete data")
        times = sorted(api.latencies)
        return dict(seconds=round(api.now, 6), rows=rows, rows_min=round(60 * rows / api.now, 3),
                    p95_s=round(times[math.ceil(.95 * len(times)) - 1], 4),
                    rejected=api.rejected, peak=api.peak, mean_active=round(api.busy_seconds / api.now, 3))


def trial(args):
    case, seed, mode, pages = args
    metrics = Runner(case, seed, pages, mode).run()
    return dict(case=case, seed=seed, mode=mode, pages=pages, **metrics)


def write(path, rows):
    with path.open("w", encoding="utf8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--pages", type=int, default=12000)
    parser.add_argument("--output", type=Path, default=Path("simulation/results"))
    args = parser.parse_args()
    if min(args.workers, args.seeds, args.pages) < 1:
        parser.error("positive arguments required")
    jobs = list(product(CASES, range(args.seeds), MODES, [args.pages]))
    Random(2026).shuffle(jobs)
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        results = list(executor.map(trial, jobs))
    results.sort(key=lambda row: (row["case"], row["seed"], row["mode"]))
    args.output.mkdir(parents=True, exist_ok=True)
    write(args.output / "trials.csv", results)
    print(f"{len(results)} complete runs, no duplicate or missing pages")


if __name__ == "__main__":
    main()
