"""Pool control tests using a virtual clock and synthetic responses."""
from collections import Counter
from concurrent.futures import Future
import heapq

import pytest

import fluxoptima as api


def controller(rates=(192,) * 8):
    return api.PoolControl(None, 0, len(rates), api.PoolFeedback(), rates, None, 0)


def wave(c, delay, speed, remaining=2000):
    base = c.checks[-1]['time'] if c.checks else 0.
    for j in range(2 * c.cap):
        t = delay if isinstance(delay, (float, int)) else delay[j % c.count]
        c.record((base + (j + 1) / speed, 200, t + .1, 1, j % c.count), c.epoch, .1)
    c.prepare(remaining, c.cap - 1)


def test_no_blind_growth_and_no_carry_over():
    c = controller()
    wave(c, 2, 16, 75)
    assert (c.cap, c.reason) == (32, 'budget')
    wave(c, 2, 16)
    assert (c.cap, c.reason) == (38, 'probe')
    c.record((20, 200, 200, 1, 0), c.epoch - 1, 0.)
    assert not c.samples
    wave(c, 2.5, 15)
    assert (c.cap, c.reason) == (32, 'rollback')
    wave(c, 2, 16)
    assert (c.cap, c.reason) == (32, 'hold')
    wave(c, 3, 11)
    assert (c.cap, c.reason) == (38, 'probe')
    wave(c, 3, 13)
    assert c.reason == 'accept'


def test_lower_window_undo_and_retry():
    c = controller()
    wave(c, .5, 25)
    assert (c.cap, c.reason) == (26, 'release')
    wave(c, .5, 18)
    assert (c.cap, c.reason) == (32, 'rollback')
    c = controller()
    wave(c, 3, 10)
    c.record((7., 429, .05, 0, 1), c.epoch, 0.)
    wave(c, 3, 12)
    assert (c.cap, c.reason) == (32, 'rollback')


def test_tail_tradeoff_still_paces():
    c = controller((192, 192))
    wave(c, [3., .3], 5.)
    assert c.shares[0] > c.shares[1]
    groups = [api._Group(i, api._Budget(200)) for i in range(2)]
    groups[1].ad.next_time = .2
    assert c.select(groups, 0, 6, 200)[1].slot == 0
    assert c.select(groups, 0, 6, 1) == (.2, groups[1])
    groups[1].ad.block = 9.
    assert c.select(groups, 0, 6, 1)[1].slot == 0
    groups[0].pending = c.shares[0]
    assert c.select(groups, 0, 6, 1) == (9., groups[1])


class Clock:
    """An in-memory future queue. Failed attempts still count against limits."""
    def __init__(self):
        self.now = 0.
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
        duration = .05 if job in (11, 13) and self.attempts[job] == 1 else (.3 + pool * .6)
        heapq.heappush(self.events, (self.now + duration, len(self.dispatch), job, pool, future))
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
                future.set_exception(api.Retryable(.5))
            else:
                assert job not in self.completed
                self.completed.add(job)
                future.set_result(api.PageResult(job, 0.))

    def sleep(self, dt):
        assert not self.events
        self.now += dt

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.mark.parametrize('limits', [[200], [200, 80, 125], [200] * 8])
def test_dispatcher(limits, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(api, 'time', clock)
    monkeypatch.setattr(api, 'wait', clock.wait)
    monkeypatch.setattr(api, 'ThreadPoolExecutor', lambda **kw: clock)
    with api.Scheduler(limits, feedback=api.PoolFeedback()) as sch:
        for batch in [range(1000), range(1000, 2200)]:
            assert sch.run(batch, None, environment='same', warm_connections=10) == sum(batch)
            status = sch.status
            assert status['policy'] == 'pool'
            assert all(1 <= v <= 10 for v in status['shares'])
            assert status['active'] == 0
            assert sch._prior is None
        for i, group in enumerate(sch.groups):
            r = group.ad.rate
            t = [time for pool, time in clock.dispatch if pool == i]
            assert t and not group.pending
            assert all(b - a >= 60/r - 1e-7 for a, b in zip(t, t[1:]))
            assert all(b - a >= 60 - 1e-7 for a, b in zip(t, t[r:]))
    assert clock.completed == set(range(2200))
    assert sum(clock.attempts.values()) == 2202


def test_inputs():
    with pytest.raises(ValueError):
        api.Scheduler([200] * 8, classic=True, feedback=api.PoolFeedback())
    with api.Scheduler([200] * 8, feedback=api.PoolFeedback()) as sch:
        assert sch.run([], None) == 0
        with pytest.raises(ValueError):
            sch.run([1], lambda *args: api.PageResult(1, float('nan')))
