import pytest
import fluxoptima as f


def ctrl(enabled=True):
    return f.BudgetControl(None, 0., 8, f.BudgetFeedback(economize=enabled),
                           [192]*8, None, 0)


def feed(c, rate=24, latency=.45, remaining=2000):
    # Include at least a wave to settle, then 192 independent intervals.
    for i in range(240):
        c.record((i/rate, 200, latency, 5, i%8), c.epoch, 0.)
    c.prepare(remaining, c.cap-1)


def test_decrease_is_opt_in_and_needs_budget():
    for enabled, rem in [(False, 5000), (True, 200)]:
        c = ctrl(enabled)
        feed(c, remaining=rem)
        assert c.cap == 32 and c.down is None


@pytest.mark.parametrize('rate,cap', [(24., 24), (23.6, 32)])
def test_rate_guard_and_validation(rate, cap):
    c = ctrl()
    feed(c)
    assert c.cap == 24 and c.committed == 32 and c.experience(1.) is None
    feed(c, rate)
    assert c.cap == c.committed == cap and c.down is None
    assert c.checks[-1]['marginal'] == pytest.approx((24-rate)/8)
    if cap == 32:
        feed(c)
        assert c.cap == 32


def test_no_compounding_rate_loss_or_floor_violation():
    c = ctrl()
    for rate in [24., 23.8, 23.8, 23.6]:
        feed(c, rate)
    assert c.cap == 24 and c.down_closed
    c = ctrl()
    for _ in range(10):
        feed(c)
    assert c.cap == 16
    feed(c, 17, .90)
    assert c.cap == 32 and c.reason == 'recover'


def test_failure_reverts_unconfirmed_reduction():
    c = ctrl()
    feed(c)
    c.record((100, 429, 0., 0, 0), c.epoch, 0)
    c.prepare(500, 12)
    assert c.cap == 32 and not c.down and c.experience(102) is None


def test_overload_recovers_before_full_validation():
    c = ctrl()
    feed(c)
    assert c.cap == 24
    for i in range(57):
        c.record((15+i/10, 200, 2.4, 10, 0), c.epoch, 0.)
    c.prepare(900, 23)
    assert c.cap == 32 and c.reason == 'recover' and c.down_closed
    assert not c.down and not c.reference and c.experience(30).cap == 32


def test_demand_above_lower_cap_does_not_probe():
    c = ctrl()
    feed(c, rate=24, latency=1.12)
    assert c.cap == 32 and not c.down
