import pytest

import fluxoptima as f


def test_opt_in_only():
    with f.Scheduler([200]) as s:
        assert s.feedback is None
    with pytest.raises(ValueError):
        f.Scheduler([200], classic=True, feedback=f.Feedback())
    with pytest.raises(ValueError):
        f.Scheduler([200], feedback=True)


def test_on_time_healthy_pool_never_bypasses_cooldown_or_window():
    with f.Scheduler([200, 200], feedback=f.Feedback()) as s:
        c = f.DualControl(s.db, 100., 2, s.feedback)
        c.risk = [8., 1.]
        a, b = s.groups
        assert c.select(s.groups, 100, 5, 2)[1] is b
        b.ad.block = 105
        assert c.select(s.groups, 100, 5, 2)[1] is a
        a.times.extend([99.] * a.ad.rate)
        assert c.select(s.groups, 100, 5, 2) == (105, b)
        b.pending = 5
        assert c.select(s.groups, 100, 5, 2) == (159, a)


def test_pressure_must_persist_and_guard_recovers():
    c = f.DualControl(None, 0., 8, f.Feedback())
    for _ in range(64):
        c.observe((0., 200, 1., 20, 0))
    c.observe((1., 200, 40., 20, 1))
    c.update(2., [1.] * 32)
    assert c.width() == 32
    for _ in range(9):
        c.observe((3., 200, 4., 20, 0))
    c.update(4., [0.] * 16)
    assert c.width() == 32
    c.update(4.75, [0.] * 16)
    assert c.width() < 32
    for _ in range(64):
        c.observe((6., 200, 1., 20, 0))
    c.update(7., [6.] * 10)
    assert c.width() == 32


def test_feedback_real_executor_no_duplicate():
    seen = []
    def fetch(job, slot):
        seen.append(job)
        return 3
    with f.Scheduler([100000, 100000], feedback=f.Feedback()) as s:
        assert s.run(list(range(100)), fetch) == 300
        assert sorted(seen) == list(range(100))
        assert all(g.pending == 0 for g in s.groups)
        assert s.status['effective'] > 0


def test_isolated_late_jobs_have_a_bounded_reserve():
    c = f.DualControl(None, 0., 8, f.Feedback())
    for _ in range(7):
        for delay in (1., 1., 1., 1., 1., 1., 1., 1., 5.):
            c.observe((0., 200, delay, 10, 0))
    c.update(5., [0.] * 6 + [4.8] * 26)
    assert c.cap < c.width() <= c.cap + 16
    c.update(12., [11.8] * 30)
    assert c.width() == c.cap


def test_finish_does_not_starve_a_lone_pool():
    with f.Scheduler([200], feedback=f.Feedback()) as s:
        c = f.DualControl(s.db, 5., 1, s.feedback)
        assert c.select(s.groups, 5., 6, 1) == (0., s.groups[0])
