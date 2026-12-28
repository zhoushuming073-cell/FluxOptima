"""Feedback scheduling for independent quota pools. Python standard library only."""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import time
from collections import deque
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from math import ceil
from statistics import mean, median
from typing import TypeVar

logger = logging.getLogger(__name__)


def get(db, key, default=None):
    row = db.execute("select value from settings where key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, **values):
    db.executemany(
        "insert or replace into settings(key,value) values (?,?)",
        [(key, json.dumps(value)) for key, value in values.items()],
    )


SETTLE, MEASURE = 8, 20
RETEST = 1200


def choose(rows, stable):
    """Paired comparisons against the incumbent, with bounded symbol-mix effects."""
    groups = {
        n: [r for r in rows if r["slots"] == n]
        for n in sorted({r["slots"] for r in rows})
    }
    base = groups[stable]
    results = []
    for n, pair in groups.items():
        if len(pair) != 2 or len(base) != 2:
            raise ValueError("Expected two windows per candidate")
        gains = []
        for r, b in zip(pair, base):
            pages = r["ppm"] / max(1, b["ppm"])
            # A different mix of sparse symbols can change rows/page independent of speed.
            volume = r["rows_min"] / b["rows_min"] if b["rows_min"] >= 100000 else pages
            gains.append(0.6 * pages + 0.4 * max(pages * 0.8, min(pages * 1.2, volume)))

        def avg(field, pair=pair):
            return mean(x[field] for x in pair)

        eligible = (
            min(gains) > 1
            and mean(gains) >= 1.04
            and avg("ppm") >= 0.98 * mean(b["ppm"] for b in base)
            and avg("rows_min") >= 0.95 * mean(b["rows_min"] for b in base)
            and avg("p95") <= max(3, 1.8 * mean(b["p95"] for b in base))
        )
        results.append(
            {
                "slots": n,
                "ppm": round(avg("ppm")),
                "rows_min": round(avg("rows_min")),
                "p95": round(avg("p95"), 3),
                "gain": round(mean(gains) - 1, 4),
                "eligible": eligible or n == stable,
            }
        )
    winner = max((r for r in results if r["eligible"]), key=lambda r: r["gain"])
    return winner["slots"], results


class SlotTune:
    def __init__(self, db, now, count):
        self.db = db
        self.total = count
        self.started = now
        self.stable = self.count = min(count, max(5, get(db, "slot_count", count)))
        self.plan = []
        self.rows = []
        self.due = now + max(0, min(RETEST, get(db, "slot_retest", 0) - time.time()))
        self.until = 0
        self.last = get(db, "slot_result", {})
        self.saturated = 0

    def abort(self, now, wait):
        if self.plan:
            self.plan = []
            self.rows = []
            self.due = now + wait
        self.count = self.stable
        self.saturated = 0

    def start(self, now, live):
        available = len(live)
        if available != self.total:
            self.total = available
            self.count = self.stable = available
            self.due = now
        if available <= 5 or now < self.due:
            return False
        # Keep 5 as a fallback only when it has at least 8% headroom.
        # A confirmed five-account incumbent must still get its control windows.
        load = sum(len(a.times) for a in live)
        room = sum(a.ad.rate for a in live[:5])
        include_five = self.stable == 5 or (
            now - self.started >= 60 and 0 < load < room * 0.92
        )
        bounds = (8, 6, 7, 5, 7, 6, 5, 8) if include_five else (8, 6, 7, 6, 7, 8)
        self.plan = [n for n in bounds if n <= available]
        if len(self.plan) < 4:
            self.plan = []
            self.due = now + 180
            return False
        if available == 7:
            self.plan = [7, 6, 5, 6, 5, 7] if include_five else [7, 6, 6, 7]
        self.rows = []
        self.count = self.plan[0]
        self.until = now + 600
        return True

    def record(self, now, sample):
        self.rows.append(dict(sample, ts=int(time.time())))
        self.plan.pop(0)
        if self.plan:
            self.count = self.plan[0]
            return self.label()
        winner, summary = choose(self.rows, self.stable)
        self.last = {
            "ts": int(time.time()),
            "previous": self.stable,
            "chosen": winner,
            "summary": summary,
            "windows": self.rows,
        }
        self.stable = self.count = winner
        self.due = now + RETEST
        put(
            self.db,
            slot_count=winner,
            slot_result=self.last,
            slot_retest=time.time() + RETEST,
        )
        logger.info(
            "账号试测结束 · 采用 %d 个账号 · %d 个采样窗口", winner, len(self.rows)
        )
        return f"两轮完成，采用 {winner} 个账号"

    def label(self):
        return f"账号试测 {len(self.rows) + 1}/{len(self.rows) + len(self.plan)} · {self.count} 个账号"

    def state(self, now):
        return {
            "selected": self.count,
            "stable_slots": self.stable,
            "available": self.total,
            "slot_testing": bool(self.plan),
            "slot_candidates": sorted(set(self.plan)),
            "slot_wait": max(0, round(self.due - now)),
            "slot_windows": self.rows if self.plan else [],
        }

    def expand_if_full(self, now, live):
        # A faster connection may make the reduced pool the new bottleneck.
        if self.count >= len(live) or self.plan:
            self.saturated = 0
            return False
        full = all(len(a.times) >= a.ad.rate * 0.965 for a in live[: self.count])
        self.saturated = self.saturated + 1 if full else 0
        if self.saturated < 4:
            return False
        self.count = self.stable = len(live)
        self.saturated = 0
        self.due = now + 180
        put(self.db, slot_count=self.count, slot_retest=time.time() + 180)
        return True


LOW, HIGH = 16, 80
WARMUP, SAMPLE = 12, 45


class AutoTune:
    """Separate the last validated limit (durable) from a temporary probe."""

    def __init__(self, db, now, count=0):
        self.pool = SlotTune(db, now, count) if count else None
        self.db = db
        self.stable = min(HIGH, max(LOW, int(get(db, "parallel_cap", 32))))
        self.cap = self.stable
        self.reference = None
        self.direction = 1
        self.step = 16
        self.misses = 0
        self.phase_key = None
        self.cooldown = now
        self.reason = "测量当前速度"
        self.history = get(db, "auto_history", [])[-20:]
        self.reset(now)

    def reset(self, now):
        self.since = now + (SETTLE if self.pool and self.pool.plan else WARMUP)
        self.load = []
        self.last_check = now

    def save(self, now):
        put(
            self.db,
            parallel_cap=self.stable,
            auto_history=self.history,
            adaptive=dict(
                stable=self.stable,
                cap=self.cap,
                testing=self.reference is not None,
                reason=self.reason,
                low=LOW,
                high=HIGH,
                wait=max(0, round(self.cooldown - now)),
                **(self.pool.state(now) if self.pool else {}),
            ),
        )

    def cancel(self, now, reason, wait=60, reduce=False):
        if self.pool:
            self.pool.abort(now, wait)
        if reduce:
            self.stable = max(LOW, self.stable - 8)
        self.cap = self.stable
        self.reference = None
        self.reason = reason
        self.cooldown = now + wait
        self.reset(now)

    @staticmethod
    def improves(old, new):
        # Never chase more requests by accepting markedly fewer bars or long stalls.
        gain = new["ppm"] / max(1, old["ppm"])
        volume_ok = new["rows_min"] >= old["rows_min"] * 0.90
        if new["cap"] > old["cap"]:
            return (
                gain >= 1.035 and volume_ok and new["p95"] <= max(3, old["p95"] * 1.8)
            )
        return volume_ok and (
            gain >= 1.035 or (gain >= 0.98 and new["p95"] < old["p95"] * 0.90)
        )

    def decide(self, now, sample):
        old = self.reference
        tested = self.cap
        if self.pool and self.pool.plan:
            self.reason = self.pool.record(now, sample)
            if not self.pool.plan:
                self.stable = self.cap = min(self.cap, 10 * self.pool.count)
                self.cooldown = now + 45
                self.misses = 0
        elif old:
            self.reference = None
            if self.improves(old, sample):
                self.stable = self.cap
                self.reason = "采用实测档位"
                self.misses = 0
                self.step = 16 if self.direction > 0 else 8
                self.cooldown = now + 40
            else:
                self.cap = self.stable
                self.reason = "收益不足，回到稳定档"
                self.direction *= -1
                self.misses += 1
                self.step = 8
                self.cooldown = now + min(360, 55 * 2 ** min(3, self.misses - 1))
        elif sample["ppm"] >= sample["target"] * 0.98 and sample["lowest"] >= 185:
            self.reason = "接近目标，保持当前档"
            self.misses = 0
        elif now < self.cooldown:
            self.reason = "保持稳定档，等待复测"
        else:
            # If there are idle slots, raising the ceiling cannot reduce response time.
            busy = sample["busy"]
            high = min(HIGH, 10 * self.pool.count) if self.pool else HIGH
            if busy < 0.76 or self.cap >= high:
                self.direction = -1
            if self.cap <= LOW:
                self.direction = 1
            candidate = min(high, max(LOW, self.cap + self.direction * self.step))
            if candidate > self.cap and busy < 0.76:
                self.reason = "在途请求较少，保持当前档"
            else:
                self.reference = sample.copy()
                self.cap = candidate
                self.reason = "上调试测" if candidate > self.stable else "下调试测"
        item = dict(
            sample,
            next_slots=self.pool.count if self.pool else sample["slots"],
            ts=int(time.time()),
            action=self.reason,
            next=self.cap,
            stable=self.stable,
        )
        self.history = (self.history + [item])[-20:]
        logger.info(
            "自适应 · %d 账号 · 上限 %d · %d 成功页/分 · %d 根/分 · P95 %.2f 秒 · %s → %d",
            sample["slots"],
            tested,
            sample["ppm"],
            sample["rows_min"],
            sample["p95"],
            self.reason,
            self.cap,
        )
        self.reset(now)

    def tick(self, now, samples, accounts, active, queue, phase, pending, route_epoch):
        previous = self.last_check
        self.last_check = now
        live = [a for a in accounts if not a.disabled]
        key = (phase, tuple(a.slot for a in live), route_epoch)
        recent = [r[1] for r in samples if r[0] > previous]
        if self.phase_key is not None and (
            key != self.phase_key or now - previous > 20
        ):
            self.cancel(now, "线路或任务变化，重新测量", 35)
        self.phase_key = key
        pool = self.pool
        if pool and pool.total != len(live):
            pool.total = pool.stable = pool.count = len(live)
            pool.due = now + 35
            self.cancel(now, "可用账号变化，重新测量", 35)
        if queue >= 32:
            if now >= self.cooldown or self.reference:
                self.cancel(now, "等待合并，降低并发", 90, reduce=True)
            else:
                self.cancel(now, "等待合并", 90)
        elif 429 in recent or any(a.ad.block > now for a in live):
            self.cancel(now, "账号退避中，暂停试测", 60)
        elif any(s == 0 or s >= 500 for s in recent):
            self.cancel(now, "网络或服务异常，暂停试测", 60)
        elif not live or pending < max(self.cap + 4, 24):
            self.cancel(now, "剩余任务较少，暂停试测", 0)
        elif pool and pool.plan and now > pool.until:
            self.cancel(now, "账号试测超时，回到稳定档", 120)
        elif pool and pool.expand_if_full(now, live):
            self.cancel(now, "当前账号接近满额，恢复全部账号", 45)
        elif (
            pool
            and not pool.plan
            and not self.reference
            and now >= self.cooldown
            and phase in (1, 2)
            and pool.start(now, live)
        ):
            self.reason = pool.label()
            self.reset(now)
        elif now >= self.since:
            if pool:
                live = live[: pool.count]
            cap = min(self.cap, 10 * len(live))
            self.load.append(min(active / cap, 1))
            elapsed = now - self.since
            if elapsed >= (MEASURE if pool and pool.plan else SAMPLE):
                selected = {a.slot for a in live}
                good = [
                    r
                    for r in samples
                    if r[0] > self.since
                    and r[1] == 200
                    and (len(r) < 5 or r[4] is None or r[4] in selected)
                ]
                if len(good) < 30 or elapsed > 60:
                    self.cancel(now, "样本不足，重新测量", 30)
                else:
                    lat = sorted(r[2] for r in good)
                    self.decide(
                        now,
                        {
                            "cap": cap,
                            "seconds": round(elapsed, 2),
                            "pages": len(good),
                            "ppm": round(len(good) * 60 / elapsed),
                            "rows_min": round(sum(r[3] for r in good) * 60 / elapsed),
                            "p95": round(lat[ceil(len(lat) * 0.95) - 1], 3),
                            "busy": round(sum(self.load) / len(self.load), 3),
                            "lowest": min(len(a.times) for a in live),
                            "slots": len(live),
                            "target": sum(
                                min(190, int(a.ad.limit * 0.96)) for a in live
                            ),
                        },
                    )
        self.save(now)


class Retryable(Exception):
    """An idempotent task failed transiently. Never use for provider throttling."""

    def __init__(self, retry_after: float = 0.25):
        if not math.isfinite(retry_after) or retry_after < 0:
            raise ValueError("Expected a nonnegative, finite delay")
        self.retry_after = retry_after
        super().__init__(f"Retry job in {retry_after} seconds")


class Throttled(Exception):
    """A provider rejected a request. Pass the Retry-After delay in seconds."""

    def __init__(self, retry_after: float = 60):
        if not math.isfinite(retry_after) or retry_after < 0:
            raise ValueError("Expected a nonnegative, finite delay")
        self.retry_after = retry_after
        super().__init__(f"Retry in {retry_after} seconds")


@dataclass
class _Budget:
    limit: int
    block: float = 0.0
    next_time: float = 0.0

    @property
    def rate(self):
        return max(1, int(self.limit * 0.96))


@dataclass
class _Group:
    slot: int
    ad: _Budget
    times: deque = field(default_factory=deque)
    pending: int = 0
    disabled: bool = False

    def trim(self, now):
        while self.times and self.times[0] <= now - 60:
            self.times.popleft()

    def due(self, now, share):
        self.trim(now)
        if self.pending >= share:
            return math.inf
        window = (
            self.times[-self.ad.rate] + 60 if len(self.times) >= self.ad.rate else 0
        )
        return max(window, self.ad.block, self.ad.next_time)

    def reserve(self, now):
        self.pending += 1
        self.times.append(now)
        self.ad.next_time = now + 60 / self.ad.rate


T = TypeVar("T")


class ResponsiveV2:
    """Size in-flight work from paced arrivals and successful service times.

    Inspect completions once a second. A larger budget must earn its place if
    response times rise. The retry and quota gates stay with the dispatcher.
    """

    interval = 1.0

    def __init__(self, db, now, count):
        self.db = db
        self.pool = self
        self.count = count
        self.cap = 4 * count
        self.changed = now
        self.reference = None
        self.hold = now
        self.anchor = None
        self.baseline = None
        self.observed = [None] * count
        self.reason = "start"

    def _set(self, now, cap, reason):
        self.cap = min(10 * self.count, max(1, cap))
        self.changed = now
        self.reason = reason
        logger.info("Concurrency limit %d (%s)", self.cap, reason)

    def tick(self, now, samples, groups, active, *_):
        # Exclude jobs started under the previous cap. During a stall there
        # is no evidence for increasing the number of outstanding requests.
        recent = [(t, dt, i) for t, code, dt, _, i in samples
                  if t > now - 6 and code == 200 and t - dt >= self.changed - 1e-8]
        if now - self.changed >= 4 and len(recent) >= 2 and recent[-1][0] - recent[0][0] >= 4:
            self._adjust(now, groups, recent)
        put(self.db, adaptive=dict(policy="responsive", cap=self.cap, pools=self.count,
                                   reason=self.reason, testing=self.reference is not None,
                                   active=active, samples=len(recent), **self._extra_status()))

    def _extra_status(self):
        return {}

    def _normal_probe(self, now):
        return True

    def _adjust(self, now, groups, recent):
        by_pool = [[] for _ in groups]
        for _, dt, slot in recent:
            by_pool[slot].append(dt)
        # The median resists single slow responses and post-outage bursts.
        latency = median(dt for _, dt, _ in recent)
        for i, values in enumerate(by_pool):
            if values:
                self.observed[i] = (now, median(values))
        estimates = [v[1] if v and now - v[0] <= 30 else latency for v in self.observed]
        loads = [min(10., g.ad.rate / 60 * dt) for g, dt in zip(groups, estimates)]
        load = sum(loads)
        # Do not let small, cumulative increases in queueing delay compound
        # into ever larger targets. Rebase on a large change in service.
        if self.baseline is not None and load > 1.4 * self.baseline and self.reference is None:
            # A window spanning two regimes is a poor baseline for a probe.
            self.baseline = None
            self.changed = now
            self.reason = "resample"
            return
        if self.baseline is None:
            self.baseline = load
        else:
            self.baseline = min(self.baseline, load)
        target = min(10 * self.count, ceil(1.08 * self.baseline) + 1)
        # The dispatcher grants ceil(cap / pool_count) + 2 per pool.
        # A slow pool may need a large share even when total demand is low.
        if max(estimates) > 1.5 * latency or max(loads) > 1.5 * load / self.count:
            target = max(target, (ceil(max(loads)) - 3) * self.count + 1)
        rate = (len(recent) - 1) / (recent[-1][0] - recent[0][0])
        if self.reference is not None:
            cap, base, speed = self.reference
            self.reference = None
            self.reason = "accepted"
            efficiency = (self.cap / cap) * (base / max(latency, 1e-9))
            if latency > 1.08 * base and (efficiency < 1.05 or rate < 1.06 * speed):
                self._set(now, cap, "rollback")
                self.hold, self.anchor = now + 120, base
                return
        if self.anchor is not None and (now >= self.hold or
                                       not .65 * self.anchor <= latency <= 1.5 * self.anchor):
            self.anchor = None
        band = max(1, int(.05 * self.cap))
        if target < self.cap - band:
            self._set(now, target, "release")
        elif target > self.cap + band and self.anchor is None and (
                rate < .975 * sum(g.ad.rate for g in groups) / 60
                or target - self.cap >= self.count):
            if not self._normal_probe(now):
                return
            self.reference = (self.cap, latency, rate)
            # When every pool needs almost all ten slots, catch up faster.
            step = 2 * self.count if min(loads) >= 8 else self.count
            self._set(now, min(target, self.cap + step), "probe")


@dataclass
class _Window:
    mid: float
    rate: float
    latency: float


@dataclass
class _Probe:
    before: _Window
    original: int
    higher: int
    started: float
    during: _Window | None = None


class ResponsiveV3(ResponsiveV2):
    """Test stale caps with an A-B-A comparison using completed work only."""

    def __init__(self, db, now, count):
        super().__init__(db, now, count)
        self.witness = None
        self.probe = None
        self.retry_at = now

    def tick(self, now, samples, groups, active, *args):
        if self.probe and (now - self.probe.started >= 30 or
                           any(g.ad.block > now for g in groups)):
            self._finish(now, False)
        super().tick(now, samples, groups, active, *args)

    def _finish(self, now, keep, demand=None):
        trial = self.probe
        self.probe = self.reference = None
        if keep:
            # Never train on a queue created by the larger cap.
            self.baseline = demand
            self.anchor = None
            self._set(now, trial.higher, "verified")
        else:
            self._set(now, trial.original, "rejected")
            self.retry_at = now + 30

    def _compare(self, now, window, groups, recent):
        trial = self.probe
        if trial.during is None:
            trial.during = window
            self._set(now, trial.original, "recheck")
            return
        # Interpolate the two same-cap observations to the midpoint of B.
        # This cancels an additive linear time trend, absent carryover.
        a, b = trial.before, trial.during
        weight = (b.mid - a.mid) / (window.mid - a.mid)
        rate = a.rate + weight * (window.rate - a.rate)
        latency = a.latency + weight * (window.latency - a.latency)
        margin = min(.04, .4 * (trial.higher / trial.original - 1))
        by_pool = [[] for _ in groups]
        for _, dt, slot in recent:
            by_pool[slot].append(dt)
        if not all(by_pool):
            self._finish(now, False)
            return
        # A2 provides a current, same-cap baseline after service has drifted.
        demand = sum(min(10., g.ad.rate / 60 * median(v)) for g, v in zip(groups, by_pool))
        keep = b.rate >= rate * (1 + margin) and b.latency <= 1.08 * latency
        self._finish(now, keep, demand)

    def _adjust(self, now, groups, recent):
        first, last = recent[0][0], recent[-1][0]
        window = _Window((first + last) / 2, (len(recent)-1) / (last-first),
                         median(dt for _, dt, _ in recent))
        if self.probe:
            self._compare(now, window, groups, recent)
            return

        previous = self.changed
        super()._adjust(now, groups, recent)
        budget = sum(g.ad.rate for g in groups) / 60
        if (self.changed != previous or self.reference is not None or now < self.retry_at
                or self.cap == 10 * self.count or window.rate >= .95 * budget
                or sum(g.pending for g in groups) < .85 * self.cap
                or any(g.ad.block > now for g in groups)
                or any(not v or v[0] != now for v in self.observed)
                or (self.anchor is not None and (now - self.changed < 24 or self.hold - now < 16))):
            self.witness = None
            return

        demand = sum(min(10., g.ad.rate / 60 * v[1]) for g, v in zip(groups, self.observed))
        if demand <= self.cap or (self.anchor is None and demand < 1.08 * self.baseline):
            self.witness = None
            return
        if not self.witness:
            self.witness = (now, demand, window.latency)
            return
        start, load, base = self.witness
        if now - start > 12:
            self.witness = None
            return
        if now - start < 6:
            return
        self.witness = None
        if not .9 * base <= window.latency <= 1.1 * base:
            return
        demand = min(load, demand)
        higher = min(10 * self.count, self.cap + ceil(self.cap / 8), ceil(1.08 * demand) + 1)
        if not self._admit(now, window, higher, budget):
            return
        self.reference = (self.cap, window.latency, window.rate)
        self.probe = _Probe(window, self.cap, higher, now)
        self._set(now, higher, "challenge")

    def _admit(self, now, window, higher, budget):
        return True


class Responsive(ResponsiveV3):
    """Admit optional A-B-A probes only when they have room to pay back."""

    def __init__(self, db, now, count):
        super().__init__(db, now, count)
        self._backlog = None
        self._samples = ()
        self.deferred = {"short_batch": 0, "persistent": 0, "queued": 0}
        self.last_check = None

    def tick(self, now, samples, groups, active, *args):
        # The dispatcher includes queued, running and delayed jobs in remaining.
        # Direct calls without a queue length still get the persistence check.
        self._backlog = max(0, args[2] - active) if len(args) > 2 else None
        self._samples = samples
        if self.anchor is not None and self.probe is None and now - self.changed >= 12:
            self._reconsider(now, groups)
        try:
            super().tick(now, samples, groups, active, *args)
        finally:
            self._samples = ()

    def _extra_status(self):
        return dict(deferred=self.deferred, last_check=self.last_check)

    @staticmethod
    def _variation(z):
        """Adjacent difference energy divided by twice the centered energy."""
        if len(z) < 32:
            return None
        center = sum(z) / len(z)
        scatter = sum((x - center)**2 for x in z)
        if scatter <= 1e-12:
            return None
        return sum((x-y)**2 for x, y in zip(z, z[1:])) / (2 * scatter)

    @staticmethod
    def _paced_by_rows(events, threshold=.75):
        # If the gap before each completion scales with its output size,
        # work may already be queued at a shared serialized stage.
        if len(events) < 32:
            return False
        sizes = [e[3] for e in events[1:]]
        gaps = [b[0]-a[0] for a, b in zip(events, events[1:])]
        x = sum(sizes) / len(sizes)
        y = sum(gaps) / len(gaps)
        cross = sum((n-x)*(g-y) for n, g in zip(sizes, gaps))
        xx = sum((n-x)**2 for n in sizes)
        yy = sum((g-y)**2 for g in gaps)
        return cross > 0 and xx > 0 and yy > 1e-12 and cross**2 > threshold * xx * yy

    def _normal_probe(self, now):
        # Strong evidence of serialized output also vetoes routine expansion.
        # Reevaluate on fresh completions every tick, without a fixed lockout.
        events = [e for e in self._samples if e[0] > now-6 and e[1] == 200
                  and e[0]-e[2] >= self.changed - 1e-8]
        if self._paced_by_rows(events, threshold=.95):
            self.deferred["queued"] += 1
            return False
        return True

    def _reconsider(self, now, groups):
        # A blocked provider always retains its own hard cooldown.
        if any(g.ad.block > now for g in groups):
            return
        prior, recent = [], []
        for e in self._samples:
            if e[0] > now-18 and e[1] == 200 and e[0]-e[2] >= self.changed-1e-8:
                (recent if e[0] > now-6 else prior).append(e)
        if len(prior) < 32 or len(recent) < 32:
            return
        if prior[-1][0]-prior[0][0] < 4 or recent[-1][0]-recent[0][0] < 4:
            return
        if median(e[2] for e in recent) > .85 * median(e[2] for e in prior):
            return
        def rate(events):
            return (len(events)-1)/(events[-1][0]-events[0][0])
        if (rate(recent) > 1.15 * rate(prior) and self._paced_by_rows(prior)
                and not self._paced_by_rows(recent)):
            self.anchor = None
            self.witness = None
            self.retry_at = now

    def _admit(self, now, window, higher, budget):
        rate = window.rate
        forecast = min(budget, rate * higher / self.cap)
        # Seconds available after two fresh observation windows, converted to
        # potential time saved. Charge one drain of the extra slots.
        payoff = None
        if self._backlog is not None:
            available = max(0., self._backlog / rate - 2 * (4 + window.latency))
            payoff = available * (1 - rate / forecast) - (higher - self.cap) / rate
        events = [e for e in self._samples if e[0] > now-18 and e[1] == 200
                  and e[0]-e[2] >= self.changed-1e-8]
        variation = self._variation([e[2] for e in events])
        decision = "probe"
        if payoff is not None and payoff <= 0:
            decision = "short_batch"
        elif self._paced_by_rows(events) or (variation is not None and variation < .5):
            decision = "persistent"
        self.last_check = dict(decision=decision, net_seconds=payoff, variation=variation)
        if decision != "probe":
            self.deferred[decision] += 1
            return False
        return True


@dataclass(frozen=True)
class Feedback:
    """Opt-in 0.5 policy switches. No additional requests or quota allowances."""

    fast: bool = True
    pools: bool = False
    finish: bool = True
    cost_aware: bool = False


class DualControl(Responsive):
    """Keep the slow optimizer separate from a reversible admission ceiling."""

    def __init__(self, db, now, count, options):
        super().__init__(db, now, count)
        self.options = options
        self.ceiling = 10 * count
        self.reserve = 0
        self.recent = deque(maxlen=max(32, count * 8))
        self.pool_times = [deque(maxlen=16) for _ in range(count)]
        self.errors = [0.] * count
        self.risk = [1.] * count
        self.spread = [0] * count
        self.slow = self.fast = None
        self.changed_fast = now
        self.last_pressure = None
        self.last_isolated = None
        self.guard = "observe"
        self.overdue = 0
        self.tails = (0., 0., 0., 0.)

    def observe(self, sample):
        _, code, dt, _, slot = sample
        self.errors[slot] = .85 * self.errors[slot] + .15 * (code != 200)
        if code != 200:
            return
        self.pool_times[slot].append(dt)
        self.recent.append(dt)
        # Capped influence: a single bad response must not close the gate.
        if self.slow is None:
            self.fast = self.slow = max(dt, 1e-6)
        value = min(3 * self.slow, dt)
        self.fast += .14 * (value - self.fast)
        self.slow += .012 * (value - self.slow)

    def width(self):
        return min(self.cap + self.reserve, self.ceiling)

    def update(self, now, started):
        if len(self.recent) < 24:
            return
        values = sorted(self.recent)
        self.tails = tuple(values[ceil(p * len(values)) - 1] for p in (.5, .9, .95, .99))
        mid, _, p95, _ = self.tails
        threshold = 2 * max(mid, self.slow, 1e-6)
        self.overdue = sum(now - start > threshold for start in started)
        if self.options.pools or self.options.finish:
            for i, times in enumerate(self.pool_times):
                if len(times) >= 6:
                    self.risk[i] = (median(times) + .2 * sorted(times)[ceil(.9*len(times))-1]) * (1+3*self.errors[i])
            typical = max(1e-6, median(self.risk))
            for i, cost in enumerate(self.risk):
                # Keep probes possible. Reuse capacity on healthy pools.
                self.spread[i] = 2 if cost > 2*typical and self.errors[i] < .05 else 0
        if not self.options.fast or now - self.changed_fast < max(.5, self.slow / 2):
            return
        # When the median is steady, isolate slow in-flight jobs instead
        # of penalizing the healthy majority. This never resends a job.
        isolated = (p95 > 2.5 * mid and mid <= 1.25 * self.slow
                    and self.overdue < .65 * self.cap and self.fast <= 1.40 * self.slow)
        if isolated and self.overdue:
            self.last_isolated = now
            self.reserve = min(2 * self.count, max(self.reserve, self.overdue))
        elif self.last_isolated is None or now - self.last_isolated >= self.slow:
            self.reserve = 0
        pressure = (self.fast > 1.30 * self.slow and p95 > 2 * mid and
                    self.overdue >= max(2, ceil(.12 * self.width())))
        if pressure:
            if self.last_pressure is None:
                self.last_pressure = now
                return
            if now - self.last_pressure < min(2., .35 * self.slow):
                return
            self.reserve = 0
            self.ceiling = min(self.ceiling, max(min(self.cap, 2*self.count),
                                                self.width() - max(1, ceil(self.width()/8))))
            self.guard = "backoff"
        else:
            self.last_pressure = None
            if self.ceiling >= 10*self.count:
                self.guard = "isolate" if self.reserve else "observe"
                return
            self.ceiling = min(10*self.count, self.ceiling + max(1,self.count//2))
            self.guard = "recover"
        self.changed_fast = now

    def select(self, groups, now, share, remaining):
        finish = self.options.finish and remaining <= self.width()
        typical = median(self.risk) if finish else 0

        def priority(g):
            # No risk score may bypass a rolling window, pacing or cooldown.
            slots = share + (self.spread[g.slot] if self.options.pools else 0)
            if finish and self.risk[g.slot] > 2 * typical:
                slots = min(slots, 1)
            due = g.due(now, min(10, max(1, slots)))
            if finish and due <= now:
                return (now, self.risk[g.slot] * (1 + g.pending / share), due)
            return (max(now, due), math.inf, due)
        group = min(groups, key=priority)
        return priority(group)[-1], group

    def _extra_status(self):
        return dict(super()._extra_status(), effective=self.width(), guard=self.guard,
                    latency=self.tails, overdue=self.overdue, pool_risk=self.risk)


@dataclass(frozen=True)
class PageResult:
    """Optional adapter telemetry. Use zero for an already-open connection."""

    rows: int
    connect_seconds: float


class CostControl(DualControl):
    """Cost-aware admission. No additional requests, retries or quota changes."""

    def __init__(self, db, now, count, options):
        super().__init__(db, now, count, options)
        self.drain_limit = None
        self.setup = deque(maxlen=32)
        self.epoch = 0
        self.events = deque(maxlen=128)
        self.before = None
        self.cost_check = {}
        self.peak = 0
        self.cool_until = now
        self.probe_step = 1
        self.left = None

    def prepare(self, remaining, active):
        self.left = remaining
        self.peak = max(self.peak, active)
        # Latch before updating either controller, even when a tick is due.
        if self.drain_limit is None and remaining <= self.width():
            self.drain_limit = self.width()
        if self.drain_limit is not None:
            self.drain_limit = min(self.drain_limit, self.width())

    def width(self):
        width = super().width()
        return min(width, self.drain_limit) if self.drain_limit is not None else width

    def record(self, sample, generation, setup):
        now, code, dt, rows, slot = sample
        if code == 200 and setup:
            self.setup.append(setup)
        # Account cooldowns and connection costs span epochs. Service
        # statistics only describe jobs dispatched at the current setting.
        if generation != self.epoch:
            if code != 200:
                self.errors[slot] = .85 * self.errors[slot] + .15
            return
        super().observe(sample)
        if code == 200:
            self.events.append((now, rows, max(0., dt - setup)))

    def _rates(self):
        if len(self.events) < max(8, self.count * 2):
            return None
        span = self.events[-1][0] - self.events[0][0]
        if span < 1.:
            return None
        rows = sum(x[1] for x in self.events) - self.events[0][1]
        return ((len(self.events) - 1) / span, rows / span,
                median(x[2] for x in self.events))

    def _set(self, now, cap, reason):
        if reason == "probe":
            cap = min(cap, self.cap + self.probe_step)
            self.before = self._rates()
        else:
            self.before = None
        if reason in ("rollback", "rejected", "release"):
            self.cool_until = now + max(1., self.slow or 0.)
        super()._set(now, cap, reason)
        self.epoch += 1
        self.events.clear()
        self.recent.clear()
        self.fast = self.slow = None
        self.last_pressure = self.last_isolated = None
        self.guard = "observe"
        self.reserve = self.overdue = 0
        self.tails = (0., 0., 0., 0.)

    def _growth(self, now):
        if self.drain_limit is not None or now < self.cool_until:
            return 0
        backlog = self.left if self.left is not None else self.cap * 10
        rates = self._rates()
        if not rates:
            return 0
        speed, _, service = rates
        typical = max(.001, service)
        setup = median(self.setup) if self.setup else 0.
        # A conservative upper estimate of how long we can use more slots.
        available = max(0., (backlog - self.cap) / speed)
        noise = median(abs(x[2] - service) for x in self.events) / typical
        step = 8 if available >= 4 * typical else 4
        if available < 2 * typical or noise > .6:
            step = 2
        if noise > .85:
            step = 1
        # Preserve the large catch-up step for stable, inexpensive links.
        if noise < .15 and setup < .10 * typical and available > typical:
            step = 2 * self.count
        else:
            step = min(step, self.count)
        cold = max(0, min(step, self.cap + step - self.peak))
        saving = available * step / (self.cap + step)
        # Only charge setup for capacity beyond this batch's high-water mark.
        cost = setup * cold / step + noise * typical * step / self.cap
        self.cost_check = dict(step=step, setup=setup, spare=max(0, self.peak-self.cap),
                               saving=saving, cost=cost, remaining=backlog)
        return step if saving > cost else 0

    def _normal_probe(self, now):
        self.probe_step = self._growth(now)
        if not self.probe_step:
            self.deferred["cost"] = self.deferred.get("cost", 0) + 1
        return bool(self.probe_step) and super()._normal_probe(now)

    def _admit(self, now, window, higher, budget):
        return (self._growth(now) >= higher - self.cap
                and super()._admit(now, window, higher, budget))

    def update(self, now, started):
        super().update(now, started)
        if self.reserve:
            self.reserve = min(self.reserve, self._growth(now))
            if not self.reserve and self.guard == "isolate":
                self.guard = "observe"

    def _adjust(self, now, groups, recent):
        if self.reference and self.before and not self.probe:
            after = self._rates()
            speed, rows, service = self.before
            if (after and after[2] > 1.2 * service and after[0] <= 1.03 * speed
                    and after[1] <= 1.03 * rows):
                original, latency, _ = self.reference
                self.reference = None
                self.anchor, self.hold = latency, now + 30
                self._set(now, original, "rollback")
                return
        super()._adjust(now, groups, recent)

    def _extra_status(self):
        return dict(super()._extra_status(), generation=self.epoch, draining=self.drain_limit is not None,
                    cost_check=self.cost_check)


@dataclass(frozen=True)
class BudgetFeedback:
    """Finite-batch policy. Disable individual controls for paired ablations."""

    adaptive_window: bool = True
    payback: bool = True
    transfer: bool = True
    detect_drift: bool = True
    economize: bool = False


@dataclass(frozen=True)
class _Experience:
    at: float
    cap: int
    service: float
    setup: float


class BudgetControl:
    """One controller per batch. At most one unconfirmed change at a time."""

    interval = 1.

    def __init__(self, db, now, count, options, rates, previous, warm_slots):
        self.db, self.options, self.count = db, options, count
        self.pool = self
        self.maximum = count * 10
        self.limit = sum(rates) / 60
        self.initial = count * 4
        self.previous = previous if options.transfer else None
        self.inherited = self.previous is not None
        self.setup_fallback = 0.
        self.drifted = self.stopped = False
        self.cap = self.initial
        if self.inherited:
            self.cap = min(self.initial + max(1, count // 2), self.previous.cap)
        self.warm = min(self.maximum, warm_slots)
        self.setup = deque(maxlen=32)
        self.epoch = 0
        self.floor = max(12, self.cap)
        self.window = self.floor if options.adaptive_window else 64
        self.samples = []
        self.trial = None
        self.reason = 'transfer' if self.inherited else 'start'
        self.checks = deque(maxlen=512)
        self.committed = self.cap
        self.service = 0.
        self.anchor = None
        self.quiet = False
        self.failed = False
        self.pace = deque(maxlen=max(96, 6*self.initial) + 1)
        self.down = None
        self.down_closed = False
        self.reference = 0.
        self.settle = self.cap

    def width(self):
        return self.cap

    def select(self, groups, now, share, remaining):
        return min(((g.due(now, share), g) for g in groups), key=lambda item: item[0])

    def record(self, sample, generation, setup):
        now, status, elapsed, _, _ = sample
        if status != 200:
            self.failed = True
            return
        if setup > 0:
            self.setup.append(setup)
        if generation == self.epoch and not self.stopped:
            self.samples.append((now, max(.000001, elapsed - setup)))
            if self.options.economize:
                if self.settle:
                    self.settle -= 1
                else:
                    self.pace.append((now, elapsed))

    def _change(self, cap, reason):
        self.cap, self.reason = cap, reason
        self.epoch += 1
        self.pace.clear()
        self.settle = cap
        if reason in ('probe', 'drift', 'rollback'):
            self.reference = 0.
        self.samples.clear()
        self.floor = max(12, self.cap)
        self.window = self.floor if self.options.adaptive_window else 64

    def _lower(self, remaining, check):
        """Validate a smaller cap against a stable rate, with bounded exposure."""
        if self.failed:
            if self.down:
                self.down = None
                self._change(self.committed, 'restore')
                check['decision'] = self.reason
                return True
            return False
        # Skip one wave from the holdout to avoid counting a boundary burst.
        # Rate deliberately includes the time spent waiting on the quota gate.
        size = max(96, self.initial * 6)
        if len(self.pace) < size + 1:
            return False
        span = self.pace[-1][0] - self.pace[0][0]
        if span <= 0:
            return False
        rate = min(self.limit, size / span)
        load = rate * mean(v for _, v in self.pace)
        check.update(window_rate=rate, demand=load)
        if self.down:
            before, reference = self.down
            self.down = None
            check.update(reference=reference, retained=rate/reference,
                         marginal=(reference-rate)/(before-self.cap))
            if rate < .99 * reference:
                self._change(before, 'restore')
                self.down_closed = True
            else:
                self.committed = self.cap
                self.reference = reference
                self.reason = 'accept_lower'
                self.pace.clear()
            check['decision'] = self.reason
            return True
        if self.reference and rate < .90 * self.reference and load > .85 * self.cap:
            # A once-adequate limit can become binding after a link slowdown.
            self.committed = self.initial
            self.reference = 0.
            self.down_closed = True
            self.anchor = None
            self._change(self.initial, 'recover')
            check['decision'] = self.reason
            return True
        if (self.down_closed or self.cap > self.initial or self.cap <= 2*self.count
                or remaining < 2*size + self.cap or rate < .80*self.limit
                or load > max(2*self.count, ceil(.75*self.cap))):
            return False
        lower = max(2*self.count, ceil(.75*self.cap))
        # Preserve the original reference across successive reductions.
        reference = self.reference or rate
        self.down = (self.cap, reference)
        check.update(reference=reference, proposed=lower)
        self._change(lower, 'lower')
        check['decision'] = self.reason
        return True

    def _cost(self):
        if self.setup:
            return median(self.setup)
        if self.previous:
            return self.previous.setup
        return self.setup_fallback

    def prepare(self, remaining, active):
        self.warm = max(self.warm, active)
        # A long validation window can strand work after an abrupt slowdown.
        # Exit a reduction early if service is busy and completions collapse.
        ref = self.down[1] if self.down else self.reference
        if (ref and active >= self.cap - 1 and len(self.pace) >= 33
                and self.pace[-1][0] - self.pace[-33][0] > 32 / (.75 * ref)):
            now = self.pace[-1][0]
            self.checks.append(dict(time=now, remaining=remaining, cap=self.cap, n=32,
                rate=32 / (now - self.pace[-33][0]), reference=ref, decision='recover'))
            self.down = None
            self.down_closed = True
            self.committed = self.initial
            self.reference = 0.
            self.anchor = None
            self._change(self.initial, 'recover')
            return
        if self.down and self.failed:
            self.down = None
            self._change(self.committed, 'restore')
            return
        if self.stopped or len(self.samples) < self.window:
            return
        delays = [s for _, s in self.samples]
        service = median(delays)
        # Robust relative uncertainty. This is a decision heuristic, not a CI.
        spread = 1.4826 * median(abs(s - service) for s in delays) / service
        error = 1.2533 * spread / math.sqrt(len(delays))
        # With a long queue, wait through a second wave to reduce the bias
        # from fast requests completing first. Short jobs cannot afford it.
        if (self.options.adaptive_window and spread > .15 and remaining > 5*self.cap
                and len(delays) < 2*self.cap):
            self.window = 2*self.cap
            return
        if self.options.adaptive_window and error > .08 and self.window < 160:
            self.window = min(160, max(self.window + 8,
                                       ceil(min(160., len(delays) * (error / .08)**2))))
            if len(delays) < self.window:
                return
        now = self.samples[-1][0]
        span = now - self.samples[0][0]
        rate = (len(delays) - 1) / max(.000001, span)
        self.samples.clear()
        if self.options.adaptive_window:
            self.window = self.floor
        check = dict(time=now, remaining=remaining, cap=self.cap, n=len(delays), service=service,
                     error=error, rate=rate, setup=self._cost(), available=self.warm)
        self.checks.append(check)
        if self.previous and not self.service and self.options.detect_drift:
            prior = self.previous.service
            if abs(math.log(service / prior)) > max(math.log(1.35), 3 * error):
                self.drifted = True
                # Downweight only the inherited capacity margin and setup
                # fallback. Discard stale service samples, never mix epochs.
                weight = min(service, prior) / max(service, prior)
                margin = round((self.cap - self.initial) * weight)
                self.committed = self.initial + margin
                self.setup_fallback = self.previous.setup * weight
                self.previous = None
                check.update(retention=weight, retained_cap=self.committed)
                self._change(self.committed, 'drift')
                check['decision'] = self.reason
                return
        if self.quiet:
            # A previous losing trial stays closed until service really changes.
            if abs(math.log(service / self.service)) < max(.35, 3 * error):
                check['decision'] = 'hold'
                return
            self.quiet = False
            self.anchor = None
        if self.trial:
            before, latency, speed = self.trial
            self.trial = None
            if (service > latency * (1 + max(.10, error))
                    and (rate < speed * 1.04 or self.cap * latency < 1.04 * before * service)):
                self._change(before, 'rollback')
                self.committed = before
                self.quiet = True
                check['decision'] = self.reason
                return
            self.committed = self.cap
        self.service = service
        # Do not compound queueing delay into the next demand forecast.
        if self.anchor is None:
            self.anchor = service
        target = min(self.maximum, ceil(1.05 * self.limit * min(service, self.anchor)))
        if self.options.economize:
            if self.down or target <= self.cap + max(1, int(.05 * self.cap)) or self.reference:
                if self._lower(remaining, check):
                    return
                if self.down:
                    self.reason = check['decision'] = 'verify_lower'
                    return
        if target <= self.cap + max(1, int(.05 * self.cap)):
            self.reason = check['decision'] = 'sufficient'
            return
        step = min(target-self.cap, self.count * (2 if spread < .16 else 1))
        if spread > .15 and (remaining <= 5*self.cap or self.cap > self.initial):
            step = min(step, max(1, self.count // 2))
        higher = self.cap + step
        # Validation requests also deliver useful results. Reserve only
        # the last wave and charge uncertainty over the exposed work.
        waves = 2 if spread > .15 and remaining > 5*higher else 1
        verification = max(waves*higher, len(delays)) if self.options.adaptive_window else 64
        free = max(0, remaining - higher)
        exposure = min(free, verification)
        current = min(self.limit, self.cap / service)
        forecast = min(self.limit, higher / service)
        saving = free * (1/current - 1/forecast)
        cold = min(step, max(0, higher - self.warm))
        cost = (self._cost() * cold + error * exposure * service) / higher
        check.update(saving=saving, cost=cost, verify=verification, cold=cold,
                     productive=free, exposure=exposure)
        if self.options.payback and (free == 0 or saving <= cost):
            self.reason = check['decision'] = 'budget'
            self.stopped = True
            return
        self.trial = self.cap, service, rate
        self._change(higher, 'probe')
        check['decision'] = self.reason

    def experience(self, now):
        if self.service and not self.failed and self.options.transfer and not self.down:
            return _Experience(now, self.committed, self.service, self._cost())

    def tick(self, now, samples, groups, active, *args):
        put(self.db, adaptive=dict(policy='budget', cap=self.cap, effective=self.cap,
            active=active, generation=self.epoch, reason=self.reason, window=self.window,
            inherited=self.inherited, drifted=self.drifted, stopped=self.stopped,
            last_check=self.checks[-1] if self.checks else None))


@dataclass(frozen=True)
class PoolFeedback:
    """Opt-in bounded pool allocation. No cross-batch controller state."""


class PoolControl:
    """Size slots for paced work, validate increases and route the final wave."""

    interval = 1.

    def __init__(self, db, now, count, options, rates, previous, warm_slots):
        self.db, self.count, self.pool = db, count, self
        self.rates = [r / 60 for r in rates]
        self.limit = sum(self.rates)
        self.initial = self.cap = 4 * count
        self.maximum = 10 * count
        self.shares = [6] * count
        self.duration = [0.] * count
        self.by_pool = [deque(maxlen=24) for _ in rates]
        self.checks = deque(maxlen=512)
        self.samples = []
        self.epoch = 0
        self.reason = 'start'
        self.trial = self.rejected = None
        self.inherited = self.drifted = self.stopped = False
        self.failed = False

    def width(self):
        return self.cap

    def record(self, sample, generation, setup):
        at, status, elapsed, _, i = sample
        if generation != self.epoch:
            return
        if status != 200:
            self.failed = True
            return
        service = float(max(1e-6, elapsed - setup))
        self.by_pool[i].append(service)
        self.samples.append((at, service))

    def prepare(self, remaining, active):
        if len(self.samples) < 2 * self.cap:
            return
        events, self.samples = self.samples, []
        at = events[-1][0]
        # The second wave excludes initially fast arrivals and most handshakes.
        tail = events[-self.cap:]
        speed = (len(tail)-1) / max(1e-6, at - tail[0][0])
        service = median(s for _, s in events)
        # Shrink sparse pools toward the global median, retaining heavy tails
        # up to a bounded multiple of each pool's own scale.
        for i, z in enumerate(self.by_pool):
            bound = 3 * median(z) if z else service
            self.duration[i] = (sum(min(s, bound) for s in z) + 2 * service) / (len(z) + 2)
        load = [min(10., r * t) for r, t in zip(self.rates, self.duration)]
        demand = sum(load)
        # One square-root headroom term for pooled slots, not one per pool.
        target = min(self.maximum, max(3 * self.count, ceil(demand + math.sqrt(demand))))
        before, choice, decision = self.cap, self.cap, 'hold'
        if self.trial:
            base, old_speed, old_service = self.trial
            self.trial = None
            # At least half of a width increase (in log units) should appear
            # as capacity rather than latency. Use both signals to reject.
            ratio = math.sqrt(self.cap / base)
            if self.cap > base:
                lost = speed <= old_speed * ratio and service >= old_service * ratio
            else:
                lost = speed < old_speed * ratio
            if self.failed or lost:
                choice, decision = base, 'rollback'
                self.rejected = (old_service, self.cap > base)
            else:
                decision = 'accept'
        else:
            step = ceil(math.sqrt(before))
            growing = target > before and speed < .98 * self.limit
            shrinking = target + step < before
            if not self.failed and (growing or shrinking):
                proposed = min(target, before + step) if growing else max(target, before - step)
                # Reconsider a losing direction only after a regime change.
                if (self.rejected and self.rejected[1] == growing
                        and .7 < service / self.rejected[0] < 1.4):
                    decision = 'hold'
                elif remaining <= 2 * proposed:
                    decision = 'budget'
                else:
                    self.trial = before, speed, service
                    self.rejected = None
                    choice, decision = proposed, 'probe' if growing else 'release'
        self.failed = False
        if choice != before:
            self.epoch += 1
            self.cap = choice
            for z in self.by_pool:
                z.clear()
        # A slow pool needs more slots to make its own rate. The shared cap
        # prevents the sum of local headroom allowances from inflating load.
        self.shares = [min(10, max(2, ceil(x * choice / demand) + 2)) for x in load]
        self.reason = decision
        self.checks.append(dict(time=at, cap=before, n=len(events), remaining=remaining,
            decision=decision, rate=speed, service=service, target=target,
            next_cap=choice, shares=self.shares, duration=self.duration.copy()))

    def select(self, groups, now, share, remaining):
        # A slow last request can extend completion past the remaining work.
        # Only the excess over the estimated launch horizon has a time cost.
        horizon = max(0, remaining - 1) / self.limit
        fastest = min(self.duration)
        def priority(g):
            due = g.due(now, self.shares[g.slot])
            excess = max(0., self.duration[g.slot] - fastest - horizon)
            return (max(now, due) + excess, due)
        group = min(groups, key=priority)
        return group.due(now, self.shares[group.slot]), group

    def tick(self, now, samples, groups, active, *args):
        put(self.db, adaptive=dict(policy='pool', cap=self.cap, effective=self.cap,
            active=active, generation=self.epoch, reason=self.reason, shares=self.shares,
            last_check=self.checks[-1] if self.checks else None))


class Scheduler:
    """One synchronous dispatcher, independent rolling windows, bounded I/O workers.

    Use a single instance per set of budgets. Pass a dedicated SQLite path to
    retain snapshots. Quota windows are local to this instance.
    Use classic=True for the original tuning policy.
    """

    def __init__(self, limits: Sequence[int], *, database=":memory:", retries=2, classic=False,
                 feedback: Feedback | BudgetFeedback | PoolFeedback | None = None):
        if not 1 <= len(limits) <= 8 or any(
            type(v) is not int or v < 1 for v in limits
        ):
            raise ValueError("Supply 1–8 positive integer requests/minute limits")
        if type(retries) is not int or retries < 0:
            raise ValueError("retries must be a nonnegative integer")
        self.groups = [_Group(i, _Budget(v)) for i, v in enumerate(limits)]
        if feedback is not None and (classic or not isinstance(feedback, (Feedback, BudgetFeedback, PoolFeedback))):
            raise ValueError("feedback requires Feedback, BudgetFeedback or PoolFeedback and classic=False")
        self._prior = None
        self.feedback = feedback
        self.classic = classic
        self.retries = retries
        self.db = sqlite3.connect(database)
        self.db.execute(
            "create table if not exists settings(key text primary key,value text)"
        )
        self.running = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.db.close()

    @property
    def status(self):
        """Last controller snapshot. No input jobs or credentials are stored."""
        return get(self.db, "adaptive", {})

    def run(self, jobs: Sequence[T], fetch: Callable[[T, int], int | PageResult], *,
            environment: str | None = None, warm_connections: int = 0) -> int:
        """Run independent jobs. fetch(job, zero_based_group) saves one page
        and returns its nonnegative row count or PageResult. Only Throttled and Retryable are retried.
        With BudgetFeedback, reuse a non-secret environment label for similar
        batches and supply the reusable connection count if available.
        """
        if type(warm_connections) is not int or warm_connections < 0:
            raise ValueError("warm_connections must be a nonnegative integer")
        if environment is not None and (not isinstance(environment, str) or not environment):
            raise ValueError("environment must be a nonempty label")
        if self.running:
            raise RuntimeError("A scheduler can only run one batch at a time")
        self.running = True
        try:
            return self._dispatch(jobs, fetch, environment, warm_connections)
        finally:
            self.running = False
            for group in self.groups:
                group.pending = 0

    def _dispatch(self, jobs, fetch, environment, warm_connections):
        samples = deque()
        active = {}
        retry = deque()
        total = cursor = 0
        pulse = time.monotonic()
        factory = AutoTune if self.classic else Responsive
        adaptive = self.feedback is not None
        budget = isinstance(self.feedback, BudgetFeedback)
        pooled = isinstance(self.feedback, PoolFeedback)
        aware = pooled or budget or (adaptive and self.feedback.cost_aware)
        policy = CostControl if aware else DualControl
        if pooled:
            control = PoolControl(self.db, pulse, len(self.groups), self.feedback,
                                  [g.ad.rate for g in self.groups], None, warm_connections)
        elif budget:
            previous = None
            if environment and self._prior and self._prior[0] == environment:
                if 0 <= pulse - self._prior[1].at <= 300:
                    previous = self._prior[1]
            self._prior = None
            control = BudgetControl(self.db, pulse, len(self.groups), self.feedback,
                                    [g.ad.rate for g in self.groups], previous, warm_connections)
        else:
            control = (policy(self.db, pulse, len(self.groups), self.feedback)
                       if adaptive else factory(self.db, pulse, len(self.groups)))
        update_at = pulse
        with ThreadPoolExecutor(max_workers=10 * len(self.groups)) as pool:
            while cursor < len(jobs) or active or retry:
                for f in list(active):
                    if not f.done():
                        continue
                    idx, g, started, attempt, generation = active.pop(f)
                    setup = 0.
                    g.pending -= 1
                    now = time.monotonic()
                    try:
                        rows = f.result()
                    except Retryable as exc:
                        if attempt >= self.retries:
                            raise
                        # A transport error delays that job only. The retry
                        # still passes through the normal rolling quota gates.
                        samples.append((now, 0, now - started, 0, g.slot))
                        delay = max(exc.retry_after, .25 * 2 ** min(attempt, 6))
                        retry.append((idx, attempt + 1, now + delay))
                    except Throttled as exc:
                        g.ad.block = max(
                            g.ad.block, now + max(exc.retry_after, 2 ** min(attempt, 6))
                        )
                        samples.append((now, 429, now - started, 0, g.slot))
                        if attempt >= self.retries:
                            raise
                        retry.append((idx, attempt + 1, g.ad.block))
                    else:
                        if isinstance(rows, PageResult):
                            setup, rows = rows.connect_seconds, rows.rows
                            if (type(setup) not in (int, float) or not math.isfinite(setup)
                                    or setup < 0):
                                raise ValueError("connect_seconds must be finite and nonnegative")
                        if type(rows) is not int or rows < 0:
                            raise ValueError("fetch must return a nonnegative integer")
                        samples.append((now, 200, now - started, rows, g.slot))
                        total += rows
                    if aware:
                        control.record(samples[-1], generation, setup)
                    elif adaptive:
                        control.observe(samples[-1])
                now = time.monotonic()
                if aware:
                    control.prepare(len(jobs) - cursor + len(retry), len(active))
                if adaptive and not (budget or pooled) and now >= update_at:
                    control.update(now, [item[2] for item in active.values()])
                    update_at = now + .2
                if now >= pulse:
                    for g in self.groups:
                        g.trim(now)
                    while samples and samples[0][0] <= now - 60:
                        samples.popleft()
                    with self.db:
                        control.tick(
                            now,
                            samples,
                            self.groups,
                            len(active),
                            0,
                            1,
                            len(jobs) - cursor + len(active) + len(retry),
                            0,
                        )
                    pulse = now + getattr(control, "interval", 5)
                if cursor == len(jobs) and not active and not retry:
                    break
                enabled = self.groups[: control.pool.count]
                width = min(control.width() if adaptive else control.cap, 10 * len(enabled))
                share = min(10, ceil(width / len(enabled)) + 2)
                if adaptive:
                    due, g = control.select(enabled, now, share, len(jobs) - cursor + len(retry))
                else:
                    due, g = min(
                        ((g.due(now, share), g) for g in enabled), key=lambda pair: pair[0]
                    )
                if len(active) >= width:
                    due = math.inf
                ready = next((item for item in retry if item[2] <= now), None)
                if ready is None and cursor == len(jobs):
                    due = max(due, min((item[2] for item in retry), default=math.inf))
                if due <= now:
                    if ready is not None:
                        retry.remove(ready)
                        idx, attempt, _ = ready
                    else:
                        idx, attempt = cursor, 0
                        cursor += 1
                    g.reserve(now)
                    future = pool.submit(fetch, jobs[idx], g.slot)
                    active[future] = (idx, g, now, attempt, control.epoch if aware else 0)
                    continue
                timeout = max(0.001, min(due, pulse) - now)
                if active:
                    wait(active, timeout=timeout, return_when=FIRST_COMPLETED)
                else:
                    time.sleep(timeout)
        if pooled:
            with self.db:
                control.tick(time.monotonic(), samples, self.groups, 0)
        if budget:
            now = time.monotonic()
            with self.db:
                control.tick(now, samples, self.groups, 0)
            experience = control.experience(now)
            if environment and experience:
                self._prior = (environment, experience)
        return total
