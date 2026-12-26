import pytest
from fluxoptima import Scheduler, Responsive


@pytest.fixture
def system():
    with Scheduler([200]*8) as s:
        c = Responsive(s.db, 0, 8)
        c.cap = 40
        c.baseline = 36.
        for g in s.groups:
            g.pending = 5
        yield c, s.groups


def events(now, n, dt):
    return [(now-5+5*i/n, 200, dt, 100, i % 8) for i in range(n+1)]


def start(c, g):
    c.tick(10, events(10, 110, 1.8), g, 40)
    assert c.cap == 40
    c.tick(16, events(16, 110, 1.8), g, 40)
    assert c.cap == 45 and c.probe.original == 40


def test_verified_uses_fresh_original_cap(system):
    c, g = system
    start(c, g)
    c.tick(24, events(24, 122, 1.89), g, 45)
    assert c.cap == 40 and c.reason == "recheck"
    c.tick(32, events(32, 112, 1.78), g, 40)
    assert c.reason == "verified" and c.cap == 45
    assert c.baseline == pytest.approx(1.78*25.6)
    assert c.reference is c.probe is None


def test_reject_apparent_gain_from_linear_trend(system):
    c, g = system
    start(c, g)
    # 22 -> 23.6 -> 26 pages/s at unequal spacing, a linear trend.
    c.tick(24, events(24, 118, 1.8), g, 45)
    c.tick(36, events(36, 130, 1.8), g, 40)
    assert c.cap == 40 and c.reason == "rejected" and c.retry_at == 66


@pytest.mark.parametrize("cause", ["latency", "timeout", "throttle", "missing"])
def test_safe_abort(system, cause):
    c, g = system
    start(c, g)
    if cause == "timeout":
        c.tick(46, [], g, 45)
    elif cause == "throttle":
        g[0].ad.block = 42
        c.tick(18, [], g, 45)
    else:
        c.tick(24, events(24, 125, 2.1 if cause == "latency" else 1.8), g, 45)
        sample = events(32, 110, 1.8)
        c.tick(32, [s for s in sample if cause != "missing" or s[4] != 2], g, 40)
    assert c.reason == "rejected" and c.cap == 40 and c.probe is None


def test_no_probe_on_idle_budget(system):
    c, g = system
    for pool in g:
        pool.pending = 1
    for t in (10, 16, 22):
        c.tick(t, events(t, 110, 1.8), g, 8)
    assert c.cap == 40 and c.witness is None
