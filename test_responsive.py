"""Safety and decision tests for the public default. No third-party services."""
import pytest

import fluxoptima as f


def events(now, latency, status=200):
    return [(now - 5 + i / 20, status, latency, 1, i % 8) for i in range(101)]


def test_no_evidence_no_growth():
    with f.Scheduler([200]*8) as s:
        c = f.Responsive(s.db, 0, 8)
        for samples in ([], events(10, 20), events(10, 1, 429), events(10, 3)[-10:]):
            c.tick(10, samples, s.groups, 32)
            assert c.cap == 32


def test_rollback_and_reopen():
    with f.Scheduler([200]*8) as s:
        c = f.Responsive(s.db, 0, 8)
        c.tick(10, events(10, 2), s.groups, 32)
        assert c.cap == 40 and s.status["testing"]
        c.tick(20, events(20, 3), s.groups, 40)
        assert c.cap == 32 and s.status["reason"] == "rollback"
        c.tick(30, events(30, 2), s.groups, 32)
        assert c.cap == 32
        c.tick(150, events(150, 2), s.groups, 32)
        assert c.cap > 32


@pytest.mark.parametrize("count", range(1, 9))
def test_starts_and_bounds(count):
    with f.Scheduler([200]*count) as s:
        s.run([1], lambda *_: 1)
        assert s.status["policy"] == "responsive" and s.status["cap"] == 4*count
        c = f.Responsive(s.db, 0, count)
        for t in range(10, 200, 10):
            samples = [(x, code, dt, r, i % count) for x, code, dt, r, i in events(t, 3)]
            c.tick(t, samples, s.groups, c.cap)
            assert 1 <= c.cap <= 10*count
        assert c.cap >= 8*count


def test_release_and_new_regime():
    with f.Scheduler([200]*8) as s:
        c = f.Responsive(s.db, 0, 8)
        c.tick(10, events(10, .5), s.groups, 32)
        low = c.cap
        assert low < 32
        c.tick(20, events(20, 2), s.groups, low)
        assert c.cap == low and c.reason == "resample"
        c.tick(30, events(30, 2), s.groups, low)
        assert c.cap > low
