import pytest

import fluxoptima as f


def make():
    return f.CostControl(None, 0., 8, f.Feedback(cost_aware=True))


def test_no_growth_once_the_last_wave_starts():
    c = make()
    c.prepare(33, 32)
    assert c.drain_limit is None
    c.prepare(32, 32)
    c.cap = 40
    c.reserve = 8
    assert c.width() == 32 and not c._normal_probe(2)
    c.ceiling = 20
    c.prepare(30, 30)
    c.ceiling = 80
    assert c.width() == 20


def test_ignore_previous_generation_but_charge_setup():
    c = make()
    c._set(1, 28, "release")
    c.record((2, 200, 2., 10, 1), 0, 1.)
    assert not c.events and not c.recent and list(c.setup) == [1.]
    c.record((3, 200, 1., 12, 2), 1, 0.)
    assert list(c.events) == [(3, 12, 1.)]
    c.record((3, 429, 1., 0, 1), 0, 0.)
    assert c.errors[1] > 0


def test_growth_pays_for_new_connections():
    c = make()
    for i in range(32):
        c.record((4 + i / 16, 200, 4., 1, 0), 0, 2.)
    c.prepare(100, 32)
    assert c._growth(6) == 0
    c.prepare(100, 40)
    assert c._growth(6) == 4
    c.prepare(400, 40)
    assert c._growth(6) == 8


def test_slow_transfer_and_no_throughput_gain_roll_back():
    c = make()
    c.reference = (32, 2., 16.)
    c.cap = 40
    c.before = (16., 160., 2.)
    for i in range(40):
        c.record((4 + i / 16, 200, 3., 10, 0), 0, 0.)
    c._adjust(7, [], [])
    assert c.cap == 32 and c.reason == "rollback" and not c.events
    assert c.epoch == 1 and c.cool_until > 7


@pytest.mark.parametrize("bad", [-.1, float("nan"), float("inf"), True, "0.5"])
def test_invalid_timings(bad):
    with f.Scheduler([200], feedback=f.Feedback(cost_aware=True)) as s:
        with pytest.raises(ValueError):
            s.run([1], lambda *_: f.PageResult(1, bad))


def test_mixed_results_quota_retry_and_batch_reset():
    calls = []
    def fetch(i, slot):
        calls.append(i)
        if len(calls) == 1:
            raise f.Throttled(0)
        return f.PageResult(2, 0.) if i % 2 else 2
    with f.Scheduler([100000] * 2, feedback=f.Feedback(cost_aware=True)) as s:
        assert s.run(range(24), fetch) == 48
        assert len(calls) == 25
        assert sum(len(g.times) for g in s.groups) == 25
        assert s.run([25], fetch) == 2
        assert s.status["draining"] and s.status["generation"] == 0
