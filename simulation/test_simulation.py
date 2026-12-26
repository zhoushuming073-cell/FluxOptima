"""Run python -m pytest -q after installing the simulation extras."""
import pytest

from .api import PageAPI


def test_api_seed_and_outage():
    a, b = (PageAPI(case, 5, 12) for case in ("fast", "outage"))
    assert (a.rows, a.jitter, a.slow) == (b.rows, b.jitter, b.slow)
    b.advance(209)
    results = []
    b.send(0, 0, lambda *args: results.append(args))
    b.advance(249)
    assert not results
    b.advance(250)
    assert results == [(200, b.rows[0], 0.)]


def test_writer_serializes_simultaneous_arrivals():
    api = PageAPI("writer", 0, 2)
    api.jitter = [1., 1.]
    api.rows = [2000, 2000]
    finishes = []
    for page in range(2):
        api.send(page, page, lambda *args: finishes.append(api.now))
    api.advance(3)
    assert finishes == [2.0625, 2.125]


def test_independent_brownout_and_retry():
    api = PageAPI("throttle", 0, 2)
    api.advance(210)
    results = []
    def save(status, rows, delay):
        results.append((status, api.now + delay))
    api.send(0, min(api.slow), save)
    api.send(1, min(set(range(8)) - api.slow), save)
    api.advance(255)
    assert results[0] == (429, 255) and results[1][0] == 200
    assert list(api.saved) == [0, 1]
    api.send(0, min(api.slow), save)
    api.advance(260)
    assert all(api.saved) and api.rejected == 1


def test_api_enforces_window():
    api = PageAPI("fast", 0, 201)
    for page in range(201):
        api.send(page, 0, lambda *args: None)
    api.advance(60)
    assert api.violations == api.rejected == 1
    api.send(200, 0, lambda *args: None)
    api.advance(62)
    assert all(api.saved)


def test_paired_results_and_quota_bound():
    pytest.importorskip("adaptive_concurrency")
    from .run import MODES, trial
    data = [trial(("fast", 3, mode, 1200)) for mode in MODES]
    assert len({r["rows"] for r in data}) == 1
    assert min(r["seconds"] for r in data) >= (1200 / 8 - 1) * 60 / 192 + .85
    assert data[-1] == trial(("fast", 3, "full", 1200))


def test_controller_switches_and_retries():
    pytest.importorskip("adaptive_concurrency")
    from .run import Runner
    full = Runner("throttle", 2, 7000, "full")
    assert full.run()["rejected"] > 0
    assert full.policy.history
    only = Runner("slow", 2, 5000, "concurrency")
    assert only.run()["peak"] > 32
    assert not only.policy.pool.plan
    pools = Runner("slow", 2, 5000, "pools")
    assert pools.run()["peak"] == 32
    assert pools.policy.pool.last
