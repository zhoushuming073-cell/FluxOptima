"""Exercise PoolFeedback with synthetic requests and a virtual clock."""

from collections import Counter
from concurrent.futures import Future
import heapq
import pytest
import fluxoptima as api


def control():
    return api.PoolControl(None, 0, 8, None, [192] * 8, None, 0)


def slots():
    return [api._Group(i, api._Budget(200), pending=4) for i in range(8)]


def test_no_dead_queue_tail():
    c = control()
    groups = slots()
    for g in groups:
        g.pending = 6
    groups[5].pending = 3
    groups[5].ad.block = 4.0
    assert c.select(groups, 0, 6, 1) == (4.0, groups[5])
    assert not c.blocked


class Clock:
    """An in-memory future queue. Failed attempts still count against limits."""

    def __init__(self):
        self.now = 0.0
        self.events = []
        self.dispatch = []
        self.attempts = Counter()
        self.completed = set()
        self.denied_until = {}

    def monotonic(self):
        return self.now

    def submit(self, fn, job, pool):
        assert self.now >= self.denied_until.get(pool, 0)
        self.attempts[job] += 1
        self.dispatch.append((pool, self.now))
        assert sum(e[3] == pool for e in self.events) < 10
        future = Future()
        duration = (
            0.05 if job in (11, 13) and self.attempts[job] == 1 else (0.3 + pool * 0.6)
        )
        heapq.heappush(
            self.events, (self.now + duration, len(self.dispatch), job, pool, future)
        )
        return future

    def wait(self, active, timeout, return_when):
        if self.events[0][0] > self.now + timeout:
            self.now += timeout
            return
        self.now = self.events[0][0]
        while self.events and self.events[0][0] <= self.now:
            _, _, job, pool, future = heapq.heappop(self.events)
            if self.attempts[job] == 1 and job == 11:
                self.denied_until[pool] = self.now + 2
                future.set_exception(api.Throttled(2))
            elif self.attempts[job] == 1 and job == 13:
                future.set_exception(api.Retryable(0.5))
            else:
                assert job not in self.completed
                self.completed.add(job)
                future.set_result(api.PageResult(job, 0.0))

    def sleep(self, dt):
        assert not self.events
        self.now += dt

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.mark.parametrize("limits", [[200], [200, 80, 125], [200] * 8])
def test_dispatcher(limits, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(api, "time", clock)
    monkeypatch.setattr(api, "wait", clock.wait)
    monkeypatch.setattr(api, "ThreadPoolExecutor", lambda **kw: clock)
    with api.Scheduler(limits, feedback=api.PoolFeedback()) as sch:
        for batch in [range(1000), range(1000, 2200)]:
            assert sch.run(batch, None, environment="same", warm_connections=10) == sum(
                batch
            )
            status = sch.status
            assert status["policy"] == "pool"
            assert all(1 <= v <= 10 for v in status["shares"])
            assert status["active"] == 0
            assert sch._prior is None
        for i, group in enumerate(sch.groups):
            r = group.ad.rate
            t = [time for pool, time in clock.dispatch if pool == i]
            assert t and not group.pending
            assert all(b - a >= 60 / r - 1e-7 for a, b in zip(t, t[1:]))
            assert all(b - a >= 60 - 1e-7 for a, b in zip(t, t[r:]))
    assert clock.completed == set(range(2200))
    assert sum(clock.attempts.values()) == 2202


def test_inputs():
    with pytest.raises(ValueError):
        api.Scheduler([200] * 8, classic=True, feedback=api.PoolFeedback())
    with api.Scheduler([200] * 8, feedback=api.PoolFeedback()) as sch:
        assert sch.run([], None) == 0
        with pytest.raises(ValueError):
            sch.run([1], lambda *args: api.PageResult(1, float("nan")))


def feed(c, latency, blocked=True, remaining=1000, connect=0):
    width = max(4, c.count) if c.ref is None else c.cap
    c.blocked = blocked
    for i in range(width):
        c.record((i + 10.0, 200, latency + connect, 1, 0), c.epoch, connect)
    c.prepare(remaining, 0)


def test_higher_service_without_pressure_does_not_cut():
    c = control()
    old = c.cap
    feed(c, 0.52, False)
    feed(c, 2.0, False)
    assert c.cap == old and not c.prior


def test_change_then_recovery_and_stale_generation():
    c = control()
    old = c.cap
    feed(c, 0.5)
    for i in range(10):
        feed(c, 0.55, False)
    feed(c, 1.8)
    assert c.cap < old and c.reason == "limit" and c.prior
    c.record((0, 200, 5.0, 1, 0), 0, 0)
    assert not c.samples
    feed(c, 1.75)
    assert c.cap == old and c.reason == "rollback" and c.rejected
    assert c.ref == 1.75


def test_congestion_cut_confirmed():
    c = control()
    old = c.cap
    feed(c, 0.55)
    feed(c, 1.8)
    feed(c, 0.63)
    assert c.cap < old and c.cuts == 1 and not c.rejected and c.prior is None
    assert c.epoch == 1


def test_quota_delay_does_not_expand():
    c = control()
    groups = slots()
    for g in groups:
        g.ad.next_time = 1.0
    assert c.select(groups, 0, 6, 1000)[0] == 1
    assert not c.blocked
    feed(c, 3.0, False)
    assert c.epoch == 0


def test_slow_connection_is_not_demand():
    c = control()
    old = c.cap
    feed(c, 0.52, connect=20.0)
    assert not c.checks and c.cap == old and c.ref == pytest.approx(0.52)
    feed(c, 3.0, remaining=2)
    assert not c.checks


def test_single_growth_and_rollback():
    c = control()
    feed(c, 1.3)
    assert c.reason == "expand" and c.grown
    high = c.cap
    feed(c, 1.3)
    assert c.expansion is None
    feed(c, 4.0)
    assert c.cap < high
    feed(c, 4.0)
    assert c.cap == high and c.rejected
    feed(c, 8.0)
    assert c.cap == high and len(c.checks) == 3


def test_failure_invalidates_window():
    c = control()
    c.record((1.0, 429, 1.0, 1, 0), 0, 0)
    feed(c, 2.0, connect=2.0)
    assert c.ref is None and c.epoch == 0 and not c.checks


@pytest.mark.parametrize("n", range(1, 9))
def test_limits_and_bound(n):
    c = api.PoolControl(None, 0, n, None, [192] * n, None, 0)
    for t in [0.5, 3.0, 0.4, 10.0, 0.9, 5.0] * 12:
        feed(c, t)
        assert 2 * n <= c.cap <= 10 * n
    assert c.cuts <= 1 and len(c.checks) <= 4


def test_no_expansion_after_unwinding_a_cut():
    c = control()
    feed(c, 0.5)
    old = c.cap
    feed(c, 1.3)
    feed(c, 1.3)
    assert c.cap == old and c.reason == "rollback"
    for i in range(8):
        feed(c, 2.0)
    assert c.cap == old and not c.grown


def test_high_dispersion_does_not_force_a_global_cut():
    c = control()
    feed(c, 0.5)
    old = c.cap
    c.blocked = True
    for i in range(c.cap):
        c.record((10.0, 200, 0.4 if i < 8 else 1.8, 1, 0), c.epoch, 0.0)
    c.prepare(200, 0)
    assert c.cap >= old and c.cuts == 0


def test_inactive_wave_refreshes_service_reference():
    c = control()
    feed(c, 0.4, False)
    feed(c, 1.1, False)
    assert c.ref == 1.1 and not c.cuts
    feed(c, 1.15)
    assert not c.cuts and c.evidence == "unknown"


def test_time_gain_must_pay_for_reduced_width():
    c = control()
    feed(c, 0.45)
    old = c.cap
    feed(c, 2.0)
    assert c.evidence == "checking"
    feed(c, 1.6)
    assert c.cap == old and c.evidence == "cut_unhelpful"
    assert c.rejected


def test_stable_capacity_under_pressure():
    c = control()
    feed(c, 0.4)
    feed(c, 1.8)
    feed(c, 0.45)
    assert c.evidence == "cut_helpful"
    feed(c, 6.0)
    assert c.cuts == 1 and c.epoch == 1


def test_dispersion_requires_consecutive_waves():
    c = control()
    feed(c, 0.52)
    for step in range(2):
        c.blocked = True
        for i in range(c.cap):
            c.record((20.0, 200, 0.25 if i < c.cap // 3 else 1.2, 1, 0), c.epoch, 0.0)
        c.prepare(400, 0)
        assert c.grown == bool(step)


def test_bad_expansion_is_never_the_rollback_target():
    c = control()
    old = c.cap
    feed(c, 1.3)
    assert c.cap > old and c.expansion
    feed(c, 4.0)
    assert c.cap == old and c.reason == "undo_expand" and c.expansion is None
    feed(c, 4.0)
    feed(c, 4.0)
    assert c.cap == old and c.reason == "rollback" and len(c.checks) == 4
    assert all(x["next_cap"] <= old for x in list(c.checks)[1:])
