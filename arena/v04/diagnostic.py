"""Same-prefix paired slow writer experiment with asynchronous completion."""
import argparse
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from math import ceil
from pathlib import Path
from unittest.mock import patch

import fluxoptima as flux
from simulation.api import PageAPI
from simulation.run import write
from arena.v03.stress import Diagnostic, PAGES, PEERS

CASES = ("writer_busy", "writer_relief")
LOCAL = ("prior", "current")
MODES = LOCAL + PEERS
CUT = 90
SEEDS = range(6500, 6520)


class WriterAPI(PageAPI):
    def __init__(self, case, seed):
        super().__init__("fast", seed, PAGES)
        self.jitter = [2*x for x in self.jitter]
        self.recover = case == "writer_relief"
        self.completed, self.prefix = [], []

    def send(self, page, pool, done):
        start = self.now
        if start < CUT:
            self.prefix.append(("send", start, page, pool))

        def record(status, rows, delay):
            if status != 200:
                raise AssertionError("Unexpected rate limit")
            if self.now < CUT:
                self.prefix.append(("done", self.now, page, pool))
            self.completed.append((self.now, self.now-start))
            done(status, rows, delay)

        # PageAPI.send schedules its network arrival synchronously.
        self.sending = page
        try:
            super().send(page, pool, record)
        finally:
            self.sending = None

    def schedule(self, when, finish):
        page = self.sending

        def arrive():
            begin = max(self.writer_free, self.now)
            speed = 128000 if self.recover and begin >= CUT else 32000
            self.writer_free = begin + self.rows[page] / speed
            PageAPI.schedule(self, self.writer_free, finish)

        PageAPI.schedule(self, when, arrive)


def window(records, lo, hi):
    dt = sorted(latency for end, latency in records if lo <= end < hi)
    if not dt:
        raise AssertionError("Empty measurement window")
    return len(dt) / (hi-lo), dt[ceil(.95*len(dt))-1]


def audit(records, events):
    opened = None
    probes = accepted = rejected = effective = eligible = 0
    for t, reason, _ in events:
        if reason == "challenge":
            if opened is not None:
                raise AssertionError("Overlapping probes")
            opened = t
            probes += 1
        elif reason in ("verified", "rejected"):
            if opened is None:
                raise AssertionError("Unmatched probe")
            if reason == "rejected":
                rejected += 1
            else:
                accepted += 1
                if opened >= 12 and t+16 <= records[-1][0] and (t+16 <= CUT or opened-12 >= CUT):
                    eligible += 1
                    before, tail = window(records, opened-12, opened)
                    post, new_tail = window(records, t+4, t+16)
                    effective += int(post >= 1.04*before and new_tail <= 1.10*tail)
            opened = None
    return dict(probes=probes, accepted=accepted, rejected_probes=rejected,
                pending_probes=int(opened is not None), eligible=eligible,
                effective=effective, censored=accepted-eligible)


def _run(case, seed, mode):
    if mode not in MODES or case not in CASES:
        raise ValueError((case,mode))
    controller = flux.ResponsiveV3 if mode == "prior" else flux.Responsive
    events = []

    class Observed(controller):
        def _set(self, now, cap, reason):
            super()._set(now, cap, reason)
            events.append((now,reason,self.cap))

    class WriterRun(Diagnostic):
        def __init__(self):
            self.api = WriterAPI(case, seed)
            self.policy = None
            self.mode = "flux" if mode in LOCAL else mode

    runner = WriterRun()
    if mode in LOCAL:
        with patch.object(flux, "Responsive", Observed):
            stats = runner.run()
    else:
        stats = runner.run()
    records = runner.api.completed
    if len(records) != PAGES or records[-1][0] < 180:
        raise AssertionError("Truncated trial")
    detail = audit(records, events)
    if mode in PEERS:
        detail = dict.fromkeys(detail, "")
    row = dict(case=case, seed=seed, mode=mode, pages=PAGES, **stats, **detail)
    for name, lo, hi in (("pre",30,CUT),("early",100,130),("post",100,180),("late",150,180)):
        rate, p95 = window(records, lo, hi)
        row[name+"_pps"] = round(rate, 6)
        row[name+"_p95_s"] = round(p95, 6)
    return row, (runner.api.prefix, [e for e in events if e[0] < CUT])


def run_pair(seed, mode):
    busy, prefix = _run(CASES[0], seed, mode)
    relief, other = _run(CASES[1], seed, mode)
    if prefix != other:
        raise AssertionError("Different histories before intervention")
    return [busy, relief]


def _job(args):
    return run_pair(*args)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    ap.add_argument("--output", type=Path, default=Path(__file__).with_name("diagnostic.csv"))
    args = ap.parse_args()
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        results = []
        for group in pool.map(_job, product(SEEDS, args.modes)):
            results.extend(group)
            if len(results)%40 == 0:
                print(len(results), flush=True)
    write(args.output, results)
