"""Compare one frozen FluxOptima policy to six external decision rules."""
import argparse
import multiprocessing
import runpy
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from itertools import product
from pathlib import Path
from random import Random
from types import SimpleNamespace
from unittest.mock import patch

import fluxoptima as flux
from simulation.run import Baseline, ConcurrencyOnly, Runner, write
from simulation.api import CASES, RPM
from .assets import asset

NAMES = {
    "flux": "FluxOptima",
    "adaptive": "adaptive-concurrency",
    "gradient": "Netflix Gradient2",
    "aimd": "Netflix AIMD",
    "pid": "AdaptivePID",
    "scrapy": "Scrapy AutoThrottle",
    "aws": "Botocore adaptive",
}
SEEDS = range(100, 110)
PAGES = 12000


@cache
def netflix(mode):
    import jpype
    if not jpype.isJVMStarted():
        jpype.startJVM("-Xmx128m", classpath=[str(asset("core.jar")), str(asset("slf.jar"))])
    name = "Gradient2Limit" if mode == "gradient" else "AIMDLimit"
    return jpype.JClass("com.netflix.concurrency.limits.limit." + name)


@cache
def pid_class():
    return runpy.run_path(str(asset("pid.py")))["AdaptivePIDLimiter"]


def make_aws(clock):
    from botocore.retries import adaptive, bucket, throttling
    return adaptive.ClientRateLimiter(
        rate_adjustor=throttling.CubicCalculator(0, clock.current_time()),
        rate_clocker=adaptive.RateClocker(clock),
        token_bucket=bucket.TokenBucket(max_rate=1, clock=clock),
        throttling_detector=SimpleNamespace(is_throttling_error=lambda status: status == 429),
        clock=clock,
    )


class Peer(Baseline):
    def __init__(self, mode, count, api):
        super().__init__(mode, count)
        self.api = api
        if mode in ("gradient", "aimd"):
            builder = netflix(mode).newBuilder().initialLimit(32).minLimit(16)
            builder = builder.maxLimit(80) if mode == "aimd" else builder.maxConcurrency(80)
            self.ctl = builder.build()
        elif mode == "pid":
            self.ctl = pid_class()(target_rtt_ms=4000, min_limit=16, max_limit=80)
        elif mode == "scrapy":
            from scrapy.extensions.throttle import AutoThrottle
            self.cap = 80
            self.ctl = AutoThrottle.__new__(AutoThrottle)
            self.ctl.target_concurrency = 8.
            self.ctl.mindelay, self.ctl.maxdelay = 0., 60.
            self.slots = [SimpleNamespace(delay=60/int(.96*RPM), last=-100.) for _ in range(count)]
        elif mode == "aws":
            self.cap = 80
            clock = SimpleNamespace(current_time=lambda: api.now)
            self.clients = [make_aws(clock) for _ in range(count)]

    def tick(self, *args):
        # These controllers update per response, not on the FluxOptima timer.
        pass

    def ticket(self):
        if self.mode == "adaptive":
            return super().ticket()
        if self.mode == "pid" and not self.ctl.try_acquire():
            raise AssertionError("PID admission mismatch")
        return (self.api.now, self.api.inflight + 1, self.group)

    def observe(self, ticket, latency, ok):
        if self.mode == "adaptive":
            return super().observe(ticket, latency, ok)
        start, outstanding, group = ticket
        status = 200 if ok else 429
        if self.mode in ("gradient", "aimd"):
            self.ctl.onSample(round(start * 1e9), round(latency * 1e9), outstanding, not ok)
            self.cap = int(self.ctl.getLimit())
        elif self.mode == "pid":
            self.cap = int(self.ctl.release(latency * 1000))
        elif self.mode == "scrapy":
            self.ctl._adjust_delay(self.slots[group], latency, SimpleNamespace(status=status))
        elif self.mode == "aws":
            self.clients[group].on_receiving_response(status=status)


def paced_group(runner):
    class Group(flux._Group):
        def due(self, now, share):
            due = super().due(now, share)
            policy = runner.policy
            if runner.mode == "scrapy":
                slot = policy.slots[self.slot]
                return max(due, slot.last + slot.delay)
            limiter = policy.clients[self.slot]
            if limiter._enabled:
                # Nonblocking version of TokenBucket's wait on the virtual clock.
                bucket = limiter._token_bucket
                bucket._refill()
                if bucket.available_capacity < 1:
                    return max(due, now + max(1e-8, bucket._sleep_amount(1)))
            return due

        def reserve(self, now):
            if runner.mode == "scrapy":
                runner.policy.slots[self.slot].last = now
            else:
                client = runner.policy.clients[self.slot]
                if client._enabled:
                    client._token_bucket.acquire(block=False)
            super().reserve(now)
    return Group


class Match(Runner):
    def controller(self, db, now, count):
        if self.mode == "flux":
            self.policy = ConcurrencyOnly(db, now, count)
        else:
            self.policy = Peer(self.mode, count, self.api)
        return self.policy

    def submit(self, fn, page, group):
        if self.mode != "flux":
            self.policy.group = group
        return super().submit(fn, page, group)

    def run(self):
        if self.mode in ("aws", "scrapy"):
            with patch.object(flux, "_Group", paced_group(self)):
                return super().run()
        return super().run()


def trial(job):
    case, seed, mode = job
    stats = Match(case, seed, PAGES, mode).run()
    return dict(case=case, seed=seed, mode=mode, pages=PAGES, **stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--output", type=Path, default=Path("arena/results"))
    args = parser.parse_args()
    jobs = list(product(CASES, SEEDS, NAMES))
    Random(218).shuffle(jobs)
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(args.workers, mp_context=ctx) as pool:
        results = list(pool.map(trial, jobs))
    results.sort(key=lambda r: (r["case"], r["seed"], r["mode"]))
    args.output.mkdir(parents=True, exist_ok=True)
    write(args.output / "trials.csv", results)
    print(f"{len(results)} validated runs")
