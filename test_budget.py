"""Policy invariants independent of the benchmark models."""
import pytest
import fluxoptima as f


def controller(previous=None, warm=0, **options):
    return f.BudgetControl(None, 0., 8, f.BudgetFeedback(**options),
                           [192]*8, previous, warm)


def fill(c, durations, setup=0):
    for i, v in enumerate(durations):
        c.record((i / 16, 200, v + setup, 5, i % 8), c.epoch, setup)


def test_observation_depends_on_noise_and_budget():
    quiet, noisy = controller(), controller()
    fill(quiet, [2.] * 32)
    fill(noisy, [1., 3.] * 16)
    for c in (quiet, noisy):
        c.prepare(1000, 32)
    assert quiet.cap > 32 and quiet.window > 32
    assert noisy.cap == 32 and not noisy.checks and noisy.window >= 64
    fill(noisy, [1., 3.] * 64)
    noisy.prepare(1000, 32)
    assert noisy.checks and noisy.checks[0]['n'] <= 160


def test_trial_must_pay_before_drain():
    for pay, expected in [(True, 32), (False, 48)]:
        c = controller(payback=pay)
        fill(c, [3.]*32, 1.)
        c.prepare(25, 32)
        assert c.cap == expected and c.stopped == pay
        assert c.checks[0]['saving'] == 0


def test_prior_cost_reused_even_when_first_wave_was_warm():
    prior = f._Experience(0., 32, 2., 3.)
    c = controller(prior, 32)
    fill(c, [2.] * 32)
    c.prepare(85, 31)
    assert c.checks[0]['setup'] == 3 and c.checks[0]['cold'] == 16
    assert c.stopped and c.cap == 32
    warm = controller(prior, 48)
    fill(warm, [2.]*32)
    warm.prepare(85, 31)
    assert warm.checks[0]['cold'] == 0 and warm.cap == 48


def test_transfer_bounded_drift_and_generations():
    c = controller(f._Experience(0, 80, 3., 1.), 45)
    assert c.inherited and c.cap == 36
    fill(c, [1.] * 36)
    c.prepare(600, 36)
    assert c.drifted and c.cap == 33 and c.previous is None
    c.record((10., 200, 9., 5, 0), 0, 0.)
    assert not c.samples
    assert c.experience(20.) is None


def test_real_dispatch_transfer_is_scoped_and_expires():
    with f.Scheduler([100000], feedback=f.BudgetFeedback()) as sch:
        for label, expected in [('a', False), ('a', True), ('b', False), (None, False)]:
            assert sch.run(range(200), lambda *_: 1, environment=label) == 200
            assert sch.status['inherited'] is expected
        sch._prior = ('b', f._Experience(f.time.monotonic() - 301, 8, 1., 1.))
        assert sch.run([1], lambda *_: 1, environment='b') == 1
        assert not sch.status['inherited']
        assert sum(len(g.times) for g in sch.groups) == 801


def test_retryable_consumes_quota_without_blocking_pool():
    order = []
    def fetch(job, pool):
        order.append(job)
        if job == 1 and order.count(job) == 1:
            raise f.Retryable()
        return 1
    with f.Scheduler([100000], feedback=f.BudgetFeedback()) as sch:
        assert sch.run([1,2,3,4], fetch) == 4
        assert order.count(1) == 2 and len(sch.groups[0].times) == 5
        assert sch.groups[0].ad.block == 0
        with pytest.raises(f.Retryable):
            sch.retries = 0
            sch.run([0], lambda *_: (_ for _ in ()).throw(f.Retryable()))
        assert sch.groups[0].pending == 0


def test_no_quota_bypass_and_invalid_hints():
    with f.Scheduler([100000], feedback=f.BudgetFeedback()) as sch:
        with pytest.raises(ValueError):
            sch.run([], lambda *_: 0, warm_connections=-1)
        with pytest.raises(ValueError):
            sch.run([], lambda *_: 0, environment='')
        sch.retries = 0
        with pytest.raises(f.Throttled):
            sch.run([0], lambda *_: (_ for _ in ()).throw(f.Throttled(10)))
        assert sch.groups[0].ad.block >= f.time.monotonic()+9


def test_validation_is_productive_but_final_wave_is_reserved():
    c = controller()
    fill(c, [3.] * 32, 1.)
    c.prepare(80, 32)
    q = c.checks[-1]
    assert c.cap == 48 and q['productive'] == q['exposure'] == 32
    assert q['saving'] == pytest.approx(1.) and q['cost'] == pytest.approx(1/3)
    assert q['verify'] == 48


@pytest.mark.parametrize('service, margin', [(2., 2), (8., 2), (40., 0)])
def test_drift_discounts_capacity_and_setup_in_both_directions(service, margin):
    c = controller(f._Experience(0., 64, 4., 2.), 40)
    fill(c, [service] * 36)
    c.prepare(300, 32)
    assert c.drifted and c.committed == c.cap == 32 + margin
    assert c._cost() == pytest.approx(2 * min(service/4, 4/service))
    assert c.epoch == 1 and not c.samples and not c.previous
    fill(c, [service] * c.cap, .7)
    assert c._cost() == pytest.approx(.7)
    c.prepare(1, 0)
    assert c.experience(1).service == pytest.approx(service)
